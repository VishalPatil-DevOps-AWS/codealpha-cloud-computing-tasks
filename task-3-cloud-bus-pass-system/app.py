"""
Cloud-Based Bus Pass System (CodeAlpha Cloud Computing - Task 3)

A stateless Flask web app for online bus ticket / pass booking.
- Server-side fare calculation  -> incorrect pricing is impossible from client
- BEGIN IMMEDIATE transactions  -> overbooking prevented even under concurrency
- Unique ticket ID + verification code (stored only as a hash)
                                 -> ticket loss / theft prevention & verification
- /health endpoint + stateless design -> ready for ALB + Auto Scaling on AWS
"""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timezone

from flask import Flask, abort, g, jsonify, redirect, render_template, request, url_for

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "bus_pass.db"))

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-in-production")

SEED_ROUTES = [
    # bus_no, source, destination, departure, arrival, fare (INR), total_seats
    ("MH-19-1001", "Shahada", "Dhule", "06:00", "08:30", 120, 40),
    ("MH-19-1002", "Shahada", "Nashik", "07:15", "13:45", 350, 45),
    ("MH-19-1003", "Dhule", "Pune", "21:00", "05:30 (+1)", 550, 40),
    ("MH-19-1004", "Nashik", "Mumbai", "08:00", "12:30", 420, 50),
    ("MH-19-1005", "Pune", "Mumbai", "09:30", "13:00", 380, 50),
    ("MH-19-1006", "Shahada", "Indore", "05:45", "12:15", 480, 36),
]


# ---------------------------------------------------------------- database
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE, timeout=30, isolation_level=None)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA journal_mode=WAL")
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bus_no TEXT NOT NULL UNIQUE,
            source TEXT NOT NULL,
            destination TEXT NOT NULL,
            departure_time TEXT NOT NULL,
            arrival_time TEXT NOT NULL,
            fare INTEGER NOT NULL CHECK (fare > 0),
            total_seats INTEGER NOT NULL CHECK (total_seats > 0)
        );
        CREATE TABLE IF NOT EXISTS bookings (
            ticket_id TEXT PRIMARY KEY,
            route_id INTEGER NOT NULL REFERENCES routes(id),
            passenger_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            travel_date TEXT NOT NULL,
            seats INTEGER NOT NULL CHECK (seats > 0),
            total_fare INTEGER NOT NULL,
            verification_hash TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'CONFIRMED'
                CHECK (status IN ('CONFIRMED', 'CANCELLED')),
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_bookings_route_date
            ON bookings(route_id, travel_date, status);
        """
    )
    if db.execute("SELECT COUNT(*) FROM routes").fetchone()[0] == 0:
        db.executemany(
            "INSERT INTO routes (bus_no, source, destination, departure_time,"
            " arrival_time, fare, total_seats) VALUES (?, ?, ?, ?, ?, ?, ?)",
            SEED_ROUTES,
        )
    db.commit()
    db.close()


def seats_booked(db, route_id, travel_date):
    row = db.execute(
        "SELECT COALESCE(SUM(seats), 0) AS n FROM bookings "
        "WHERE route_id = ? AND travel_date = ? AND status = 'CONFIRMED'",
        (route_id, travel_date),
    ).fetchone()
    return row["n"]


def hash_code(code):
    return hashlib.sha256(code.encode()).hexdigest()


# ------------------------------------------------------------------- pages
@app.route("/health")
def health():
    """Health check used by ALB / Docker / Auto Scaling to route traffic."""
    try:
        get_db().execute("SELECT 1")
        return jsonify(status="healthy", service="bus-pass-system",
                       time=datetime.now(timezone.utc).isoformat())
    except Exception:
        return jsonify(status="unhealthy"), 503


@app.route("/")
def index():
    travel_date = request.args.get("date") or date.today().isoformat()
    source = (request.args.get("source") or "").strip()
    destination = (request.args.get("destination") or "").strip()
    db = get_db()
    query = "SELECT * FROM routes WHERE 1=1"
    params = []
    if source:
        query += " AND source LIKE ?"
        params.append(f"%{source}%")
    if destination:
        query += " AND destination LIKE ?"
        params.append(f"%{destination}%")
    routes = []
    for r in db.execute(query + " ORDER BY departure_time", params):
        r = dict(r)
        r["seats_available"] = r["total_seats"] - seats_booked(db, r["id"], travel_date)
        routes.append(r)
    return render_template("index.html", routes=routes, travel_date=travel_date,
                           source=source, destination=destination,
                           today=date.today().isoformat())


@app.route("/book/<int:route_id>", methods=["GET", "POST"])
def book(route_id):
    db = get_db()
    route = db.execute("SELECT * FROM routes WHERE id = ?", (route_id,)).fetchone()
    if route is None:
        abort(404)
    travel_date = request.values.get("date") or date.today().isoformat()
    error = None

    if request.method == "POST":
        name = (request.form.get("passenger_name") or "").strip()
        phone = re.sub(r"[\s-]", "", request.form.get("phone") or "")
        try:
            seats = int(request.form.get("seats") or 0)
        except ValueError:
            seats = 0
        # NOTE: any 'fare'/'total_fare' sent by the client is deliberately
        # IGNORED. Price is always computed on the server from the route
        # table -> incorrect / tampered pricing is impossible.

        if not name:
            error = "Passenger name is required."
        elif not re.fullmatch(r"\+?\d{10,13}", phone):
            error = "Enter a valid phone number (10-13 digits)."
        elif not (1 <= seats <= 10):
            error = "Seats must be between 1 and 10 per booking."
        elif travel_date < date.today().isoformat():
            error = "Travel date cannot be in the past."
        else:
            # BEGIN IMMEDIATE takes the write lock up-front, so the
            # availability check + insert are atomic: two users racing for
            # the last seats cannot both succeed (no overbooking).
            db.execute("BEGIN IMMEDIATE")
            try:
                available = route["total_seats"] - seats_booked(db, route_id, travel_date)
                if seats > available:
                    db.execute("ROLLBACK")
                    error = (f"Only {available} seat(s) left on this bus for "
                             f"{travel_date}. Booking not made.")
                else:
                    ticket_id = "BP-" + secrets.token_hex(4).upper()
                    code = f"{secrets.randbelow(900000) + 100000}"  # 6-digit code
                    total_fare = route["fare"] * seats  # server-side fare
                    db.execute(
                        "INSERT INTO bookings VALUES (?, ?, ?, ?, ?, ?, ?, ?,"
                        " 'CONFIRMED', ?)",
                        (ticket_id, route_id, name, phone, travel_date, seats,
                         total_fare, hash_code(code),
                         datetime.now(timezone.utc).isoformat()),
                    )
                    db.execute("COMMIT")
                    booking = get_booking(db, ticket_id)
                    return render_template("confirmation.html", booking=booking,
                                           verification_code=code)
            except Exception:
                db.execute("ROLLBACK")
                raise

    available = route["total_seats"] - seats_booked(db, route_id, travel_date)
    return render_template("book.html", route=dict(route), travel_date=travel_date,
                           seats_available=available, error=error,
                           today=date.today().isoformat())


def get_booking(db, ticket_id):
    row = db.execute(
        "SELECT b.*, r.bus_no, r.source, r.destination, r.departure_time,"
        " r.arrival_time, r.fare AS fare_per_seat FROM bookings b"
        " JOIN routes r ON r.id = b.route_id WHERE b.ticket_id = ?",
        (ticket_id.strip().upper(),),
    ).fetchone()
    return dict(row) if row else None


@app.route("/retrieve", methods=["GET", "POST"])
def retrieve():
    """Ticket-loss prevention: a lost ticket can be re-fetched with the
    ticket ID + the phone number used while booking."""
    booking, error = None, None
    if request.method == "POST":
        db = get_db()
        found = get_booking(db, request.form.get("ticket_id") or "")
        phone = re.sub(r"[\s-]", "", request.form.get("phone") or "")
        if found and found["phone"] == phone:
            booking = found
        else:
            error = "No booking found for that ticket ID and phone number."
    return render_template("retrieve.html", booking=booking, error=error)


@app.route("/verify", methods=["GET", "POST"])
def verify():
    """Conductor / gate verification: ticket ID + verification code.
    The code is compared against its stored hash, so a stolen ticket ID
    alone is not enough to travel (theft prevention)."""
    result, booking = None, None
    if request.method == "POST":
        db = get_db()
        found = get_booking(db, request.form.get("ticket_id") or "")
        code = (request.form.get("verification_code") or "").strip()
        if (found and hmac.compare_digest(found["verification_hash"], hash_code(code))
                and found["status"] == "CONFIRMED"):
            result, booking = "VALID", found
        elif found and found["status"] == "CANCELLED" and \
                hmac.compare_digest(found["verification_hash"], hash_code(code)):
            result, booking = "CANCELLED", found
        else:
            result = "INVALID"
    return render_template("verify.html", result=result, booking=booking)


@app.route("/cancel", methods=["POST"])
def cancel():
    """Cancel with ticket ID + verification code; seats are restored
    automatically because availability only counts CONFIRMED bookings."""
    db = get_db()
    ticket_id = (request.form.get("ticket_id") or "").strip().upper()
    code = (request.form.get("verification_code") or "").strip()
    found = get_booking(db, ticket_id)
    if found and hmac.compare_digest(found["verification_hash"], hash_code(code)):
        db.execute("UPDATE bookings SET status = 'CANCELLED' WHERE ticket_id = ?",
                   (ticket_id,))
        return render_template("retrieve.html", booking=get_booking(db, ticket_id),
                               error=None, message="Booking cancelled. Seats released.")
    return render_template("retrieve.html", booking=None,
                           error="Cancellation failed: wrong ticket ID or verification code.")


@app.route("/api/routes")
def api_routes():
    """JSON API (same data the UI uses) - handy for a mobile app / load tests."""
    travel_date = request.args.get("date") or date.today().isoformat()
    db = get_db()
    out = []
    for r in db.execute("SELECT * FROM routes ORDER BY departure_time"):
        r = dict(r)
        r["seats_available"] = r["total_seats"] - seats_booked(db, r["id"], travel_date)
        r["travel_date"] = travel_date
        out.append(r)
    return jsonify(out)


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
