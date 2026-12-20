# Task 2 — Detecting Data Leaks Using SQL Injection

A lightweight cloud-ready web system that secures user data against SQL
injection with a **double-layer security protocol**, **AES-256 encryption at
rest**, and a **capability code mechanism** controlling access to decrypted
data. Every blocked attack and denied access is recorded in a leak-detection
audit log shown on a security dashboard.

## Objective mapping

| Task requirement | How it is implemented |
|---|---|
| Build a cloud system that secures user data against SQL injection | Flask web app + SQLite (swappable for RDS), Dockerfile included, deployable on AWS EC2/Lightsail (guide below) |
| Use AES-256 encryption for credentials & sensitive info | Sensitive fields (email, phone, secret note) encrypted with **AES-256-GCM** (`cryptography`), 32-byte key from `AES256_KEY` env var, fresh random nonce per value. Passwords are **hashed** (PBKDF2-HMAC-SHA256, 200k iterations) — see note below |
| Capability code mechanism to inject SQL securely & control server access | Server issues short-lived (5 min), single-use, unguessable capability codes (scoped `view_decrypted`) only after the admin secret is presented. Sensitive operations require a valid code; codes are stored only as SHA-256 hashes. Missing/invalid/expired/reused code → denied + logged |
| Double-layer security protocol | **Layer 1:** SQLi detection filter blocks + logs attacks. **Layer 2:** parameterized queries everywhere + AES-256-GCM at rest (even if a payload slipped past Layer 1, it can never become SQL, and leaked DB rows are ciphertext) |
| Accessible over the internet, no heavy requirements | Single small Python app, runs on a 512 MB instance; `0.0.0.0:$PORT`, `/health` endpoint, Docker image |

## Architecture

```mermaid
flowchart TD
    U[User / Attacker<br/>browser] -->|HTTP| F[Flask app<br/>EC2 / Lightsail / Docker]
    F --> L1{Layer 1: SQLi detection filter<br/>OR 1=1 · UNION SELECT · DROP · comments · SLEEP...}
    L1 -->|attack detected| BLOCK[⛔ Block 400<br/>+ audit_log: time, IP, endpoint,<br/>payload type & snippet]
    L1 -->|clean input| L2[Layer 2: parameterized queries<br/>values never become SQL]
    L2 --> DB[(SQLite / RDS<br/>email, phone, note = AES-256-GCM ciphertext<br/>password = PBKDF2 hash)]
    F --> CAP{Capability code valid?<br/>scoped · 5-min · single-use · hashed at rest}
    CAP -->|yes| DEC[🔓 Decrypt & show record<br/>code consumed]
    CAP -->|no| DENY[🔒 Denied 403 + audit log]
    BLOCK --> DASH[📊 Security dashboard<br/>leak-detection log]
    DENY --> DASH
```

## How each protection works

### Layer 1 — Detection filter (`detect_sqli` in `app.py`)
Regex patterns for: tautologies (`' OR '1'='1`, `OR 1=1`), `UNION SELECT`,
stacked queries (`'; DROP TABLE ...`), DDL/DML keywords, SQL comments
(`--`, `/*`), schema probing (`information_schema`, `sqlite_master`),
time-based probes (`SLEEP(`, `BENCHMARK(`), `xp_cmdshell`. Applied to every
user input (register, login, search, admin). A hit returns HTTP 400 and is
written to `audit_log` with timestamp, IP, endpoint, payload type and snippet.
A lone apostrophe (e.g. *O'Brien*) is deliberately not blocked.

### Layer 2 — Parameterized queries + AES-256-GCM
Every query uses `?` placeholders — user input is sent to the DB separately
from the SQL text, so it can never change the query's meaning. Sensitive
fields are encrypted before storage: `base64(nonce ‖ AES-256-GCM ciphertext)`.
GCM is authenticated encryption, so tampered ciphertext fails to decrypt.
Normal search results are **masked** (`al***`); full values need a capability code.

> **Hashing vs encryption:** passwords must never be recoverable, so they are
> one-way **hashed** (PBKDF2 + per-user salt) and verified by comparison.
> Email/phone/notes must be readable by an authorized admin later, so they
> are **encrypted** (reversible, with the key).

### Capability codes
Capability-based security: holding an unguessable code *is* the permission —
scoped, expiring, and single-use, so a leaked code is nearly useless.

1. Admin presents `ADMIN_SECRET` (env var) to `POST /capability`.
2. Server generates `secrets.token_urlsafe(18)`, stores only its SHA-256 hash
   with scope `view_decrypted` and a 5-minute expiry, shows the code once.
3. `POST /admin/view-decrypted` with a valid code decrypts one record and
   consumes the code. Anything else → 403 + audit-log entry.

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Recommended: set real secrets (placeholders shown in .env.example)
export AES256_KEY=$(python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())")
export ADMIN_SECRET="choose-a-strong-secret"

python app.py            # http://127.0.0.1:5000
```

Without `AES256_KEY`/`ADMIN_SECRET` the app still runs with documented **dev
fallbacks** (a warning is printed) — never use those in production.

## Demo: attack blocked vs normal search works

1. Register a user, then search their username → found, email/phone masked. ✅
2. Click any **"Try:"** demo-attack button on the home page, or call the API:

```bash
curl "http://127.0.0.1:5000/api/search?q=alice"                      # 200, masked result
curl "http://127.0.0.1:5000/api/search?q=' OR '1'='1"               # 400 Blocked (TAUTOLOGY_OR)
curl "http://127.0.0.1:5000/api/search?q=' UNION SELECT username, password_hash FROM users --"
# 400 Blocked (UNION_SELECT)
curl "http://127.0.0.1:5000/api/search?q='; DROP TABLE users; --"   # 400 Blocked, table intact
```

3. Open `/dashboard` → every attempt is in the leak-detection log with time,
   IP, endpoint, payload type and payload.
4. Try **View decrypted** without a code → 403 denied + logged. Issue a code
   with the admin secret, use it → decrypted record; reuse it → denied.

## Tests

```bash
python -m unittest -v test_app.py
```

6 tests verify: normal register/search/login works · apostrophe names are not
false-positives · 6 SQLi payloads + login bypass are blocked (400) and logged
and the `users` table survives `DROP TABLE` · sensitive fields are ciphertext
(not plaintext) in the DB and the password is a PBKDF2 hash · capability code
required (no code / wrong secret / reuse all denied + logged; valid code
decrypts; code stored only as hash) · dashboard + health endpoint.

## Cloud deployment (AWS)

**Option A — Lightsail / EC2 + Docker (simplest, internet-accessible):**
```bash
# On a small Ubuntu instance (512 MB RAM is enough):
sudo apt update && sudo apt install -y docker.io
git clone <your-repo-url> && cd task-2-sql-injection-data-leak-detection
docker build -t sqli-guard .
docker run -d -p 80:5000 \
  -e AES256_KEY="<base64-32-byte-key>" \
  -e ADMIN_SECRET="<strong-secret>" \
  -v sqli-data:/data -e DB_PATH=/data/app.db sqli-guard
```
Open port 80 in the instance firewall/security group; put it behind HTTPS
(Lightsail load balancer / Caddy / nginx + Let's Encrypt) for real use.

**Option B — EC2 + RDS:** run the app on EC2 as above and move data to Amazon
RDS (PostgreSQL/MySQL) by swapping the `sqlite3` connection for the RDS driver
— all queries are already parameterized, so only the connection layer and
`?`→`%s` placeholders change. Store `AES256_KEY`/`ADMIN_SECRET` in AWS Secrets
Manager / SSM Parameter Store, never in code or git.

## Project structure

```
task-2-sql-injection-data-leak-detection/
├── app.py             # Flask app: Layer-1 filter, AES-256-GCM, capability codes, UI, dashboard
├── test_app.py        # 6 unittest tests (normal flow, attacks, encryption, capability)
├── requirements.txt   # Flask, cryptography
├── Dockerfile         # python:3.12-slim, non-root, /health
├── .env.example       # placeholder env vars (no real secrets)
├── .gitignore
└── README.md
```

## Security notes / limitations
- The Layer-1 filter is defense-in-depth, not the primary defense —
  parameterized queries (Layer 2) are what actually make injection impossible.
- Rotate `AES256_KEY`/`ADMIN_SECRET` if exposed; losing the AES key means
  encrypted fields cannot be recovered (by design).
- For production add HTTPS, rate limiting, and a real admin login in front of
  `/capability` and `/dashboard`.
