"""
Task 1: Data Redundancy Removal System
---------------------------------------
Identifies and classifies incoming data as UNIQUE, REDUNDANT or
FALSE_POSITIVE, validates every new entry against existing data, and
appends only unique, verified entries to the database.

Database: SQLite by default. For the cloud, set DATABASE_URL to an
AWS RDS MySQL URL (see README) - no code change needed.
"""
import hashlib
import os
import re
from difflib import SequenceMatcher

from flask import Flask, jsonify, redirect, render_template, request, url_for
from sqlalchemy import Column, DateTime, Integer, String, create_engine, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime, timezone

# ---------------------------------------------------------------- config
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///redundancy.db")
engine = create_engine(DATABASE_URL, future=True)
SessionLocal = sessionmaker(bind=engine, future=True)
Base = declarative_base()

app = Flask(__name__)

# Similarity thresholds
NEAR_NAME = 0.85      # names this similar "look" like the same person
NEAR_KEY = 0.90       # email/phone this similar = same key with a typo


# ---------------------------------------------------------------- models
class Record(Base):
    __tablename__ = "records"
    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(160), nullable=False, unique=True, index=True)
    phone = Column(String(20), nullable=False, unique=True, index=True)
    city = Column(String(80), nullable=False)
    # SHA-256 of the normalised record; UNIQUE = database-level guard so a
    # duplicate can never be inserted even if two requests race.
    data_hash = Column(String(64), nullable=False, unique=True, index=True)
    classification = Column(String(20), nullable=False, default="UNIQUE")
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


class Attempt(Base):
    """Audit log of every submission, used for the statistics panel."""
    __tablename__ = "attempts"
    id = Column(Integer, primary_key=True)
    email = Column(String(160))
    classification = Column(String(20), nullable=False)
    reason = Column(String(255))
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))


Base.metadata.create_all(engine)


# ------------------------------------------------------- normalisation
def normalize_name(value):
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def normalize_email(value):
    return (value or "").strip().lower()


def normalize_phone(value):
    digits = re.sub(r"\D", "", value or "")
    if len(digits) > 10:            # drop country code, e.g. +91
        digits = digits[-10:]
    return digits


def normalize_city(value):
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def normalize(data):
    return {
        "name": normalize_name(data.get("name")),
        "email": normalize_email(data.get("email")),
        "phone": normalize_phone(data.get("phone")),
        "city": normalize_city(data.get("city")),
    }


def data_hash(n):
    raw = f"{n['name']}|{n['email']}|{n['phone']}|{n['city']}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def validate(n):
    """Field-level validation. Returns an error string or None."""
    if len(n["name"]) < 2:
        return "Name must be at least 2 characters."
    if not EMAIL_RE.match(n["email"]):
        return "Please enter a valid email address."
    if len(n["phone"]) != 10:
        return "Phone must be a 10-digit number."
    if len(n["city"]) < 2:
        return "City must be at least 2 characters."
    return None


# ------------------------------------------------------- similarity
def similarity(a, b):
    """Blend of character similarity (difflib) and token overlap."""
    if not a or not b:
        return 0.0
    char_sim = SequenceMatcher(None, a, b).ratio()
    ta, tb = set(a.split()), set(b.split())
    token_sim = len(ta & tb) / max(len(ta | tb), 1)
    return max(char_sim, token_sim)


# ------------------------------------------------------- classification
def classify(session, n):
    """
    Check normalised data `n` against every existing record.

    Returns (classification, reason, matched_record_or_None):
      REDUNDANT      - exact hash match, same email/phone key, or a
                       near-duplicate (very similar name AND a key field
                       that differs only by a typo). Blocked.
      FALSE_POSITIVE - looks like an existing record (similar name/city)
                       but BOTH key fields (email, phone) clearly differ,
                       so it is a different person. Verified and allowed.
      UNIQUE         - no meaningful similarity. Allowed.
    """
    h = data_hash(n)
    existing = session.query(Record).all()

    for r in existing:  # 1. exact duplicate (SHA-256 hash)
        if r.data_hash == h:
            return "REDUNDANT", f"Exact duplicate of record #{r.id} (SHA-256 hash match).", r

    for r in existing:  # 2. same key field = same identity
        if r.email == n["email"]:
            return "REDUNDANT", f"Email already exists in record #{r.id}.", r
        if r.phone == n["phone"]:
            return "REDUNDANT", f"Phone already exists in record #{r.id}.", r

    best, best_score = None, 0.0
    for r in existing:  # 3. fuzzy / near-duplicate analysis
        name_sim = similarity(n["name"], r.name.lower())
        city_sim = similarity(n["city"], r.city.lower())
        # Compare email local-parts only (domains like example.com would
        # inflate similarity) and phones digit-position by digit-position.
        email_sim = similarity(n["email"].split("@")[0], r.email.split("@")[0])
        phone_sim = (sum(a == b for a, b in zip(n["phone"], r.phone))
                     / max(len(r.phone), 1))
        looks_same = name_sim >= NEAR_NAME and city_sim >= NEAR_NAME

        if looks_same and (email_sim >= NEAR_KEY or phone_sim >= NEAR_KEY):
            return ("REDUNDANT",
                    f"Near-duplicate of record #{r.id}: name {name_sim:.0%} similar "
                    f"and a key field differs only slightly (likely a typo).", r)
        if looks_same and name_sim > best_score:
            best, best_score = r, name_sim

    if best is not None:  # 4. similar-looking, but keys verified different
        return ("FALSE_POSITIVE",
                f"Looks similar to record #{best.id} (name {best_score:.0%} similar, "
                f"same city) but email and phone are different - verified as a "
                f"different person, so it was allowed.", best)

    return "UNIQUE", "No matching or similar record found.", None


def add_record(data):
    """Validate -> classify -> append only if unique/verified."""
    n = normalize(data)
    error = validate(n)
    if error:
        return {"status": "INVALID", "message": error}

    session = SessionLocal()
    try:
        classification, reason, _ = classify(session, n)
        session.add(Attempt(email=n["email"], classification=classification,
                            reason=reason[:255]))

        if classification == "REDUNDANT":
            session.commit()  # keep the audit log, block the record
            return {"status": "REDUNDANT", "message": "Duplicate blocked. " + reason}

        record = Record(
            name=(data.get("name") or "").strip().title(),
            email=n["email"], phone=n["phone"],
            city=(data.get("city") or "").strip().title(),
            data_hash=data_hash(n), classification=classification,
        )
        session.add(record)
        try:
            session.commit()
        except IntegrityError:  # unique-constraint safety net
            session.rollback()
            return {"status": "REDUNDANT",
                    "message": "Duplicate blocked by database unique constraint."}
        return {"status": classification, "message": reason, "id": record.id}
    finally:
        session.close()


def get_stats(session):
    total = session.query(func.count(Record.id)).scalar() or 0
    attempts = session.query(func.count(Attempt.id)).scalar() or 0
    blocked = (session.query(func.count(Attempt.id))
               .filter(Attempt.classification == "REDUNDANT").scalar() or 0)
    false_pos = (session.query(func.count(Record.id))
                 .filter(Record.classification == "FALSE_POSITIVE").scalar() or 0)
    return {
        "total_records": total,
        "total_attempts": attempts,
        "duplicates_blocked": blocked,
        "false_positives_allowed": false_pos,
        "redundancy_percent": round(blocked / attempts * 100, 1) if attempts else 0.0,
    }


SEED_DATA = [
    {"name": "Aarav Sharma", "email": "aarav.sharma@example.com",
     "phone": "9876543210", "city": "Pune"},
    {"name": "Priya Nair", "email": "priya.nair@example.com",
     "phone": "9123456780", "city": "Kochi"},
    {"name": "Rohan Mehta", "email": "rohan.mehta@example.com",
     "phone": "9988776655", "city": "Mumbai"},
    {"name": "Sneha Desai", "email": "sneha.desai@example.com",
     "phone": "9012345678", "city": "Nashik"},
    {"name": "Karan Singh", "email": "karan.singh@example.com",
     "phone": "9345678901", "city": "Delhi"},
]


# ---------------------------------------------------------------- routes
@app.route("/")
def index():
    q = (request.args.get("q") or "").strip().lower()
    session = SessionLocal()
    try:
        query = session.query(Record).order_by(Record.id.desc())
        records = query.all()
        if q:
            records = [r for r in records
                       if q in r.name.lower() or q in r.email
                       or q in r.phone or q in r.city.lower()]
        return render_template("index.html", records=records,
                               stats=get_stats(session), q=q,
                               result=request.args.get("result"),
                               status=request.args.get("status"))
    finally:
        session.close()


@app.route("/add", methods=["POST"])
def add():
    result = add_record(request.form.to_dict())
    return redirect(url_for("index", result=result["message"],
                            status=result["status"]))


@app.route("/seed", methods=["POST"])
def seed():
    added = sum(1 for row in SEED_DATA
                if add_record(row)["status"] in ("UNIQUE", "FALSE_POSITIVE"))
    return redirect(url_for(
        "index", status="UNIQUE",
        result=f"Demo data loaded: {added} new record(s) added, "
               f"{len(SEED_DATA) - added} duplicate(s) blocked."))


@app.route("/api/records")
def api_records():
    session = SessionLocal()
    try:
        return jsonify({
            "stats": get_stats(session),
            "records": [{"id": r.id, "name": r.name, "email": r.email,
                         "phone": r.phone, "city": r.city,
                         "classification": r.classification,
                         "data_hash": r.data_hash}
                        for r in session.query(Record).all()],
        })
    finally:
        session.close()


@app.route("/api/check", methods=["POST"])
def api_check():
    """Dry-run validation: classify without inserting."""
    n = normalize(request.get_json(force=True, silent=True) or {})
    error = validate(n)
    if error:
        return jsonify({"status": "INVALID", "message": error}), 400
    session = SessionLocal()
    try:
        classification, reason, _ = classify(session, n)
        return jsonify({"status": classification, "message": reason})
    finally:
        session.close()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
