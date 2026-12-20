# Task 1: Data Redundancy Removal System

**CodeAlpha — Cloud Computing Internship**

A web application that keeps a (cloud) database clean and accurate: every new
entry is validated against the existing data and classified before it is
stored, so duplicates never enter the database, while genuinely different
records that merely *look* similar are still accepted.

![Python](https://img.shields.io/badge/Python-3.12-blue) ![Flask](https://img.shields.io/badge/Flask-3.x-black) ![AWS Ready](https://img.shields.io/badge/AWS-EC2%20%2F%20Elastic%20Beanstalk%20%2B%20RDS-orange)

---

## 🎯 Objective — how each requirement is met

| Requirement | Implementation |
|---|---|
| Design a system that identifies and classifies data as **redundant or false positive** | Every submission is classified as `UNIQUE`, `REDUNDANT` (exact / key / near-duplicate) or `FALSE_POSITIVE` (similar-looking, but key fields verified different) in `classify()` in `app.py`. |
| Implement a **validation mechanism** to check new data against existing data | Field validation (email format, 10-digit phone, …) → normalisation → SHA-256 hash comparison → key-field (email/phone) check → fuzzy similarity check (`difflib` + token overlap) against all existing records. |
| **Prevent duplicate data** from being added into the cloud database | Duplicates are blocked in application logic **and** by database `UNIQUE` constraints on `email`, `phone` and `data_hash` (safety net against race conditions). |
| Append **only unique and verified** data entries | Only `UNIQUE` and verified `FALSE_POSITIVE` records are inserted; every attempt is written to an audit log (`attempts` table). |
| Ensure database **accuracy and efficiency** by removing/avoiding redundancy | Normalisation (case, spacing, `+91` phone prefix) catches disguised duplicates; indexed hash/key lookups; live statistics show total records, duplicates blocked, false positives allowed and redundancy %. |

## ✨ Features

- Add-record form (name, email, phone, city) with instant classification result
- Exact duplicate detection via **SHA-256 hash** of the normalised record
- Near-duplicate detection via **fuzzy similarity** (character + token similarity)
- **False-positive handling** — same name/city but different email & phone = a
  different person, verified and allowed (not wrongly rejected)
- Statistics dashboard: total records, submissions checked, duplicates blocked,
  false positives allowed, redundancy rate %
- Records table with classification badges, live **search**, one-click **demo data**
- JSON API: `GET /api/records`, `POST /api/check` (dry-run classification)
- Cloud-ready: SQLite locally, **AWS RDS MySQL** in the cloud via one env variable
- Dockerfile included for container deployment

## 🏗️ Architecture

```mermaid
flowchart TD
    U[User / Browser] -->|Submit record| F[Flask Web App]
    F --> V{Field validation}
    V -->|Invalid| R1[Reject with message]
    V -->|Valid| N[Normalise data<br/>case, spacing, phone format]
    N --> H[SHA-256 hash]
    H --> C{Classify vs existing records}
    C -->|Hash / email / phone match<br/>or near-duplicate| R2[REDUNDANT<br/>blocked + audit log]
    C -->|Similar name & city<br/>but keys differ| FP[FALSE POSITIVE<br/>verified & allowed]
    C -->|No similarity| UQ[UNIQUE]
    FP --> DB[(Database<br/>SQLite locally /<br/>AWS RDS MySQL in cloud)]
    UQ --> DB
    DB --> S[Stats dashboard + records table]
```

**Classification logic (in order):**
1. **Exact match** — SHA-256 hash of normalised `name|email|phone|city` already exists → `REDUNDANT`
2. **Key match** — same email or same phone as an existing record → `REDUNDANT`
3. **Near-duplicate** — name ≥ 85% similar, same city, and email/phone differs only slightly (typo) → `REDUNDANT`
4. **False positive** — name ≥ 85% similar and same city, but **both** email and phone clearly differ → verified different person → allowed
5. Otherwise → `UNIQUE`

## 🛠️ Tech Stack

- **Backend:** Python 3.12, Flask 3
- **Database:** SQLAlchemy ORM — SQLite (local) / MySQL on AWS RDS (cloud)
- **Frontend:** HTML + CSS (Jinja2 templates)
- **Deployment:** Gunicorn, Docker, AWS EC2 / Elastic Beanstalk

## ▶️ How to Run Locally

```bash
# 1. Clone the repository and enter this folder
git clone <your-repo-url>
cd task-1-data-redundancy-removal-system

# 2. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the app
python app.py
```

Open **http://127.0.0.1:5000** in your browser, click **Load demo data**, then
try adding the same person again (blocked) and a similar-named different
person (allowed as false positive).

### Run the tests

```bash
python test_app.py     # 7 tests: unique, exact/key/near duplicates blocked,
                       # false positive allowed, invalid rejected, UI + API
```

## 🧪 Sample Test Cases

| # | Input (after seeding demo data) | Expected result |
|---|---|---|
| 1 | Aarav Sharma, aarav.sharma@example.com, 9876543210, Pune *(already seeded)* | 🔴 `REDUNDANT` — exact duplicate (hash match), blocked |
| 2 | `aarav SHARMA`, `AARAV.SHARMA@example.com`, `+91 98765 43210`, pune | 🔴 `REDUNDANT` — normalisation exposes the duplicate |
| 3 | A Sharma, **aarav.sharma@example.com**, 9000000001, Delhi | 🔴 `REDUNDANT` — email key already exists |
| 4 | Aarav Sharm, aarav.sharm@example.com, 9000000002, Pune | 🔴 `REDUNDANT` — near-duplicate (typo) |
| 5 | Aarav Sharma, aarav.s99@example.org, 8765432109, Pune | 🟡 `FALSE_POSITIVE` — similar name/city, different email & phone → allowed |
| 6 | Meera Joshi, meera.joshi@example.com, 9654321098, Nagpur | 🟢 `UNIQUE` — added |
| 7 | X, not-an-email, 123, Pune | 🔴 `INVALID` — validation failed |

## ☁️ Cloud Deployment Guide (AWS)

The app reads its database connection from the `DATABASE_URL` environment
variable, so moving to the cloud needs **no code change**:

```bash
# Local (default)
DATABASE_URL=sqlite:///redundancy.db

# AWS RDS MySQL (cloud database)
DATABASE_URL=mysql+pymysql://<username>:<password>@<rds-endpoint>:3306/redundancy_db
```

### Option A — EC2 + RDS
1. **RDS:** AWS Console → RDS → Create database → MySQL (free tier). Note the
   endpoint, username and password; create a database named `redundancy_db`.
   In its security group, allow inbound MySQL (3306) from your EC2 instance.
2. **EC2:** Launch an Ubuntu instance, open port 5000 (or 80) in its security group.
3. SSH in and deploy:
   ```bash
   sudo apt update && sudo apt install -y python3-pip python3-venv git
   git clone <your-repo-url> && cd task-1-data-redundancy-removal-system
   python3 -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   export DATABASE_URL="mysql+pymysql://<username>:<password>@<rds-endpoint>:3306/redundancy_db"
   gunicorn --bind 0.0.0.0:5000 app:app
   ```
4. Open `http://<ec2-public-ip>:5000`.

### Option B — Elastic Beanstalk + RDS
1. Create the RDS MySQL database as above.
2. Elastic Beanstalk → Create application → Python platform → upload this
   project as a zip (or use the EB CLI: `eb init -p python-3.12 && eb create`).
3. Configuration → Software → Environment properties → add `DATABASE_URL`
   with the RDS connection string.
4. Deploy — Beanstalk provides a public URL and handles scaling/health checks.

### Option C — Docker
```bash
docker build -t redundancy-removal .
docker run -p 5000:5000 \
  -e DATABASE_URL="mysql+pymysql://<username>:<password>@<rds-endpoint>:3306/redundancy_db" \
  redundancy-removal
```

> 🔒 Never commit real credentials. Pass `DATABASE_URL` through environment
> variables / AWS Secrets Manager only.

## 📁 Project Structure

```
task-1-data-redundancy-removal-system/
├── app.py               # Flask app: normalisation, hashing, classification, routes, API
├── test_app.py          # 7 automated tests (python test_app.py / pytest)
├── requirements.txt     # Flask, SQLAlchemy, PyMySQL, Gunicorn
├── Dockerfile           # Container deployment
├── .gitignore
├── templates/
│   └── index.html       # Dashboard UI (form, stats, records, search)
└── static/
    └── style.css
```
