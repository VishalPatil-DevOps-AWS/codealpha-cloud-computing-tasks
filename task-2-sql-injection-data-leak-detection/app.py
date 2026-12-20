"""
Task 2 - Detecting Data Leaks Using SQL Injection
==================================================
Double-layer security protocol:
  Layer 1: SQL-injection detection filter (pattern matching) -> block + audit log
  Layer 2: Parameterized queries everywhere + AES-256-GCM encryption at rest
Plus: short-lived, single-use *capability codes* for sensitive operations
      (viewing decrypted data), and PBKDF2 password hashing.

Run:  python app.py        (http://127.0.0.1:5000)
Test: python -m unittest -v test_app.py
"""
import base64
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import Flask, g, jsonify, redirect, render_template_string, request, url_for

# --------------------------------------------------------------------------- #
# Configuration (environment variables; safe dev fallbacks for local demo)    #
# --------------------------------------------------------------------------- #
def _load_aes_key() -> bytes:
    """Return a 32-byte (AES-256) key.

    Production: set AES256_KEY to base64/hex of 32 random bytes, e.g.
        python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"
    Dev fallback (documented, NOT for production): derived from a fixed string
    so the demo runs out of the box.
    """
    raw = os.environ.get("AES256_KEY", "").strip()
    if raw:
        for decoder in (lambda s: base64.b64decode(s, validate=True),
                        lambda s: bytes.fromhex(s)):
            try:
                key = decoder(raw)
                if len(key) == 32:
                    return key
            except Exception:
                pass
        raise ValueError("AES256_KEY must be base64 or hex encoding of exactly 32 bytes")
    print("[WARN] AES256_KEY not set - using DEV fallback key. Set it in production!")
    return hashlib.sha256(b"dev-only-fallback-key-change-me").digest()


AES_KEY = _load_aes_key()
ADMIN_SECRET = os.environ.get("ADMIN_SECRET", "change-me-admin-secret")
CAPABILITY_TTL_MINUTES = int(os.environ.get("CAPABILITY_TTL_MINUTES", "5"))

# --------------------------------------------------------------------------- #
# Layer 1 - SQL injection detection filter                                    #
# --------------------------------------------------------------------------- #
# (payload_type, compiled pattern). Ordered most-specific first.
SQLI_PATTERNS = [
    ("UNION_SELECT",      re.compile(r"\bunion\b\s+(all\s+)?\bselect\b", re.I)),
    ("TAUTOLOGY_OR",      re.compile(r"(\bor\b|\band\b)\s+['\"]?\w+['\"]?\s*=\s*['\"]?\w+", re.I)),
    ("TAUTOLOGY_QUOTE",   re.compile(r"'\s*(or|and)\s+'", re.I)),
    ("STACKED_QUERY",     re.compile(r";\s*(drop|delete|insert|update|alter|create|truncate|exec)\b", re.I)),
    ("DDL_DML_KEYWORD",   re.compile(r"\b(drop\s+table|delete\s+from|insert\s+into|truncate\s+table|alter\s+table)\b", re.I)),
    ("SQL_COMMENT",       re.compile(r"(--|/\*|\*/|#\s*$)", re.I)),
    ("SCHEMA_PROBE",      re.compile(r"\b(information_schema|sqlite_master|pg_catalog|sysobjects)\b", re.I)),
    ("TIME_BASED",        re.compile(r"\b(sleep|benchmark|pg_sleep|waitfor\s+delay)\s*\(", re.I)),
    ("XP_CMDSHELL",       re.compile(r"\bxp_\w+", re.I)),
    ("QUOTE_ESCAPE",      re.compile(r"'\s*;\s*", re.I)),
]


def detect_sqli(value: str):
    """Return payload_type string if value looks like SQL injection, else None.
    A lone apostrophe (e.g. O'Brien) is intentionally NOT blocked."""
    if not value:
        return None
    for name, pattern in SQLI_PATTERNS:
        if pattern.search(value):
            return name
    return None


# --------------------------------------------------------------------------- #
# Layer 2a - AES-256-GCM encryption at rest for sensitive fields              #
# --------------------------------------------------------------------------- #
def encrypt_field(plaintext: str) -> str:
    """AES-256-GCM: fresh random 12-byte nonce per value.
    Stored as base64(nonce || ciphertext+tag). GCM also authenticates,
    so tampering with the stored value is detected on decrypt."""
    nonce = os.urandom(12)
    ciphertext = AESGCM(AES_KEY).encrypt(nonce, plaintext.encode(), None)
    return base64.b64encode(nonce + ciphertext).decode()


def decrypt_field(stored: str) -> str:
    raw = base64.b64decode(stored)
    return AESGCM(AES_KEY).decrypt(raw[:12], raw[12:], None).decode()


def mask(value: str) -> str:
    return (value[:2] + "***") if len(value) > 2 else "***"


# --------------------------------------------------------------------------- #
# Passwords: one-way hashing (PBKDF2-HMAC-SHA256), never encryption           #
# --------------------------------------------------------------------------- #
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt_b64, digest_b64 = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                      base64.b64decode(salt_b64), int(iterations))
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# App factory                                                                 #
# --------------------------------------------------------------------------- #
def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or os.environ.get("DB_PATH", "app.db")

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB_PATH"])
            g.db.row_factory = sqlite3.Row
            g.db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    email_enc TEXT NOT NULL,       -- AES-256-GCM ciphertext
                    phone_enc TEXT NOT NULL,       -- AES-256-GCM ciphertext
                    secret_note_enc TEXT NOT NULL, -- AES-256-GCM ciphertext
                    password_hash TEXT NOT NULL,   -- PBKDF2 hash, never plaintext
                    created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL, ip TEXT, endpoint TEXT,
                    payload_type TEXT, payload_snippet TEXT,
                    action TEXT NOT NULL, detail TEXT);
                CREATE TABLE IF NOT EXISTS capability_codes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code_hash TEXT UNIQUE NOT NULL,  -- SHA-256 hash only
                    scope TEXT NOT NULL, expires_at TEXT NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
            """)
            g.db.commit()
        return g.db

    @app.teardown_appcontext
    def _close(_exc):
        conn = g.pop("db", None)
        if conn:
            conn.close()

    def now():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    def log(action, payload_type="", snippet="", detail=""):
        # Parameterized insert - even the attack payload is stored safely.
        db().execute(
            "INSERT INTO audit_log (ts, ip, endpoint, payload_type, payload_snippet, action, detail)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (now(), request.remote_addr, request.path, payload_type,
             (snippet or "")[:200], action, detail))
        db().commit()

    def guard(*values):
        """Layer 1: scan inputs; on hit, log + return (payload_type, value)."""
        for value in values:
            hit = detect_sqli(value or "")
            if hit:
                log("BLOCKED", hit, value, "SQL injection attempt blocked by Layer-1 filter")
                return hit, value
        return None

    def blocked_response(hit):
        payload_type, value = hit
        msg = f"Blocked: possible SQL injection ({payload_type}). Attempt logged."
        if request.path.startswith("/api/") or request.is_json:
            return jsonify(error=msg, payload_type=payload_type), 400
        return page("⛔ Attack blocked", f"<p class='bad'>{msg}</p>"
                    f"<p>Payload: <code>{escape(value)}</code></p>"
                    "<p>See it in the <a href='/dashboard'>security dashboard</a>.</p>"), 400

    def escape(s):
        return (str(s).replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace('"', "&quot;"))

    # ------------------------------- UI ------------------------------------ #
    def page(title, body):
        return render_template_string(PAGE, title=title, body=body)

    @app.route("/")
    def index():
        conn = db()
        total_users = conn.execute("SELECT COUNT(*) c FROM users").fetchone()["c"]
        blocked = conn.execute(
            "SELECT COUNT(*) c FROM audit_log WHERE action='BLOCKED'").fetchone()["c"]
        denied = conn.execute(
            "SELECT COUNT(*) c FROM audit_log WHERE action='DENIED'").fetchone()["c"]
        return page("🛡️ SQL Injection Data-Leak Detection", f"""
        <p>Double-layer security: <b>Layer 1</b> injection-detection filter (block + log) ·
           <b>Layer 2</b> parameterized queries + AES-256-GCM encryption at rest ·
           capability codes guard decrypted data.</p>
        <div class="stats"><div>👥 Users<b>{total_users}</b></div>
        <div>⛔ Attacks blocked<b>{blocked}</b></div>
        <div>🔒 Capability denials<b>{denied}</b></div></div>

        <h2>1. Register user (sensitive fields encrypted)</h2>
        <form method="post" action="/register">
          <input name="username" placeholder="Username" required>
          <input name="email" placeholder="Email (encrypted)" required>
          <input name="phone" placeholder="Phone (encrypted)" required>
          <input name="secret_note" placeholder="Secret note (encrypted)">
          <input name="password" type="password" placeholder="Password (hashed)" required>
          <button>Register</button></form>

        <h2>2. Login</h2>
        <form method="post" action="/login">
          <input name="username" placeholder="Username" required>
          <input name="password" type="password" placeholder="Password" required>
          <button>Login</button></form>

        <h2>3. Search user (safe, masked results)</h2>
        <form method="get" action="/search">
          <input name="q" placeholder="Username to search" required>
          <button>Search</button></form>

        <h2>4. Demo attacks — try to leak data</h2>
        <p>Each payload is sent to the search box. All must be <b>blocked + logged</b>,
           while a normal search above keeps working.</p>
        {''.join(f'<form method="get" action="/search" class="inline">'
                 f'<input type="hidden" name="q" value="{escape(p)}">'
                 f'<button class="danger">Try: <code>{escape(p)}</code></button></form>'
                 for p in DEMO_PAYLOADS)}

        <h2>5. Capability code — view decrypted data (admin)</h2>
        <p>Step A: exchange the admin secret for a short-lived, single-use capability code.<br>
           Step B: present the code to decrypt one user's record. No code = denied + logged.</p>
        <form method="post" action="/capability">
          <input name="admin_secret" type="password" placeholder="Admin secret (env ADMIN_SECRET)" required>
          <button>Issue capability code</button></form>
        <form method="post" action="/admin/view-decrypted">
          <input name="username" placeholder="Username" required>
          <input name="capability_code" placeholder="Capability code" required>
          <button>View decrypted</button></form>
        <p><a href="/dashboard">📊 Security dashboard / leak-detection log →</a></p>""")

    @app.route("/register", methods=["POST"])
    def register():
        f = request.form
        hit = guard(f.get("username"), f.get("email"), f.get("phone"), f.get("secret_note"))
        if hit:
            return blocked_response(hit)
        try:
            # Layer 2: parameterized query - values can never become SQL.
            db().execute(
                "INSERT INTO users (username, email_enc, phone_enc, secret_note_enc,"
                " password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (f["username"].strip(), encrypt_field(f["email"].strip()),
                 encrypt_field(f["phone"].strip()), encrypt_field(f.get("secret_note", "")),
                 hash_password(f["password"]), now()))
            db().commit()
        except sqlite3.IntegrityError:
            return page("⚠️ Exists", "<p class='bad'>Username already exists.</p>"), 409
        log("ALLOWED", "", f["username"], "User registered (fields encrypted)")
        return page("✅ Registered",
                    f"<p>User <b>{escape(f['username'])}</b> saved. Email/phone/note are "
                    "AES-256-GCM ciphertext in the DB; password is a PBKDF2 hash.</p>")

    @app.route("/login", methods=["POST"])
    def login():
        f = request.form
        hit = guard(f.get("username"), f.get("password"))
        if hit:
            return blocked_response(hit)
        row = db().execute("SELECT * FROM users WHERE username = ?",
                           (f["username"].strip(),)).fetchone()
        if row and verify_password(f["password"], row["password_hash"]):
            log("ALLOWED", "", f["username"], "Login success")
            return page("✅ Welcome", f"<p>Logged in as <b>{escape(f['username'])}</b>.</p>")
        log("DENIED", "LOGIN", f.get("username", ""), "Bad credentials")
        return page("❌ Login failed", "<p class='bad'>Invalid username or password.</p>"), 401

    @app.route("/search")
    @app.route("/api/search")
    def search():
        q = request.args.get("q", "")
        hit = guard(q)
        if hit:
            return blocked_response(hit)
        # Parameterized LIKE with escaped wildcards.
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        rows = db().execute(
            "SELECT username, email_enc, phone_enc, created_at FROM users"
            " WHERE username LIKE ? ESCAPE '\\' ORDER BY username", (like,)).fetchall()
        results = [{"username": r["username"],
                    "email": mask(decrypt_field(r["email_enc"])),
                    "phone": mask(decrypt_field(r["phone_enc"])),
                    "created_at": r["created_at"]} for r in rows]
        if request.path.startswith("/api/"):
            return jsonify(results=results)
        items = "".join(f"<li><b>{escape(r['username'])}</b> — {escape(r['email'])} · "
                        f"{escape(r['phone'])}</li>" for r in results) or "<li>No match.</li>"
        return page("🔎 Search results", f"<p>Query: <code>{escape(q)}</code> "
                    f"(masked — full data needs a capability code)</p><ul>{items}</ul>")

    @app.route("/dashboard")
    def dashboard():
        rows = db().execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 100").fetchall()
        trs = "".join(
            f"<tr><td>{r['ts']}</td><td>{escape(r['ip'] or '-')}</td><td>{escape(r['endpoint'])}</td>"
            f"<td>{escape(r['payload_type'] or '-')}</td><td><code>{escape(r['payload_snippet'] or '')}</code></td>"
            f"<td class='{'bad' if r['action'] in ('BLOCKED','DENIED') else 'ok'}'>{r['action']}</td>"
            f"<td>{escape(r['detail'] or '')}</td></tr>" for r in rows)
        return page("📊 Security dashboard — leak-detection log",
                    "<table><tr><th>Time (UTC)</th><th>IP</th><th>Endpoint</th><th>Type</th>"
                    f"<th>Payload</th><th>Action</th><th>Detail</th></tr>{trs}</table>"
                    if trs else "<p>No events yet. Try a demo attack on the home page.</p>")

    # --------------------- Capability code mechanism ----------------------- #
    @app.route("/capability", methods=["POST"])
    def issue_capability():
        secret = request.form.get("admin_secret", "")
        if not hmac.compare_digest(secret, ADMIN_SECRET):
            log("DENIED", "CAPABILITY", "", "Wrong admin secret - code not issued")
            return page("🔒 Denied", "<p class='bad'>Invalid admin secret. Attempt logged.</p>"), 403
        code = secrets.token_urlsafe(18)  # unguessable, shown exactly once
        expires = datetime.now(timezone.utc) + timedelta(minutes=CAPABILITY_TTL_MINUTES)
        db().execute(
            "INSERT INTO capability_codes (code_hash, scope, expires_at, used, created_at)"
            " VALUES (?, ?, ?, 0, ?)",
            (hashlib.sha256(code.encode()).hexdigest(), "view_decrypted",
             expires.isoformat(timespec="seconds"), now()))
        db().commit()
        log("ALLOWED", "CAPABILITY", "", f"Capability code issued (scope=view_decrypted, {CAPABILITY_TTL_MINUTES} min, single-use)")
        if request.is_json or "application/json" in request.headers.get("Accept",""):
            return jsonify(capability_code=code, scope="view_decrypted",
                           expires_at=expires.isoformat(timespec="seconds"))
        return page("🎟️ Capability code issued",
                    f"<p>Code (shown once, expires in {CAPABILITY_TTL_MINUTES} min, single-use):</p>"
                    f"<p><code class='big'>{escape(code)}</code></p>"
                    "<p>Use it in Step B on the <a href='/'>home page</a>.</p>")

    @app.route("/admin/view-decrypted", methods=["POST"])
    def view_decrypted():
        username = request.form.get("username", "").strip()
        code = request.form.get("capability_code", "").strip()
        hit = guard(username)
        if hit:
            return blocked_response(hit)
        row = db().execute(
            "SELECT * FROM capability_codes WHERE code_hash = ? AND scope = 'view_decrypted'",
            (hashlib.sha256(code.encode()).hexdigest(),)).fetchone() if code else None
        valid = (row and not row["used"]
                 and datetime.fromisoformat(row["expires_at"]) > datetime.now(timezone.utc))
        if not valid:
            reason = "missing/invalid/expired/reused capability code"
            log("DENIED", "CAPABILITY", username, f"Decrypted view denied: {reason}")
            if request.is_json:
                return jsonify(error=f"Denied: {reason}"), 403
            return page("🔒 Denied", f"<p class='bad'>Denied: {reason}. Attempt logged.</p>"), 403
        # Consume the code (single-use) before revealing anything.
        db().execute("UPDATE capability_codes SET used = 1 WHERE id = ?", (row["id"],))
        user = db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        db().commit()
        if not user:
            return page("⚠️ Not found", "<p class='bad'>No such user (code consumed).</p>"), 404
        log("ALLOWED", "CAPABILITY", username, "Decrypted record viewed with valid capability code")
        data = {"username": user["username"], "email": decrypt_field(user["email_enc"]),
                "phone": decrypt_field(user["phone_enc"]),
                "secret_note": decrypt_field(user["secret_note_enc"])}
        if request.is_json:
            return jsonify(data)
        return page("🔓 Decrypted record", "<ul>" + "".join(
            f"<li><b>{k}:</b> {escape(v)}</li>" for k, v in data.items()) + "</ul>"
            "<p>Capability code consumed — it cannot be reused.</p>")

    @app.route("/health")
    def health():
        return jsonify(status="ok")

    return app


DEMO_PAYLOADS = [
    "' OR '1'='1",
    "admin' --",
    "' UNION SELECT username, password_hash FROM users --",
    "'; DROP TABLE users; --",
    "' OR 1=1 --",
]

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }}</title><style>
body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;
background:#0f172a;color:#e2e8f0} a{color:#38bdf8} h1{font-size:1.5rem} h2{margin-top:2rem}
input{padding:.55rem;margin:.25rem;border-radius:8px;border:1px solid #334155;
background:#1e293b;color:#e2e8f0} button{padding:.55rem 1rem;border:0;border-radius:8px;
background:#0284c7;color:#fff;cursor:pointer;margin:.25rem} button.danger{background:#7f1d1d}
form.inline{display:block} code{background:#1e293b;padding:.15rem .4rem;border-radius:6px}
code.big{font-size:1.1rem} .bad{color:#f87171} .ok{color:#4ade80}
.stats{display:flex;gap:1rem;flex-wrap:wrap}.stats div{background:#1e293b;padding:1rem;
border-radius:12px;min-width:150px}.stats b{display:block;font-size:1.6rem}
table{border-collapse:collapse;width:100%;font-size:.85rem}th,td{border:1px solid #334155;
padding:.4rem;text-align:left;vertical-align:top}</style></head>
<body><h1>{{ title }}</h1>{{ body|safe }}<hr><p><a href="/">🏠 Home</a> ·
<a href="/dashboard">📊 Dashboard</a></p></body></html>"""

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
