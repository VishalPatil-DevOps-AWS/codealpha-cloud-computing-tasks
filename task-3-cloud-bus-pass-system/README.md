# 🚌 Cloud-Based Bus Pass System

**CodeAlpha Cloud Computing Internship — Task 3**

An online bus ticket / pass booking system designed to be hosted on the cloud:
passengers search routes, book seats, and get a verifiable digital ticket —
with protection against ticket loss, ticket theft, incorrect pricing and
overbooking, and an architecture that scales out automatically under traffic.

## How each task objective is met

| Objective | Implementation |
|---|---|
| Online ticket booking hosted on the cloud | Flask web app + SQLite, packaged with `Dockerfile` / `docker-compose.yml`, deployable to AWS Elastic Beanstalk / EC2 / ECS (steps below) |
| Prevent ticket **loss** | Ticket is stored server-side; **Retrieve Ticket** page re-fetches it anytime with Ticket ID + phone number — no printout needed |
| Prevent ticket **theft** | Every booking gets a unique Ticket ID **and** a 6-digit verification code (stored only as a SHA-256 hash). The **Verify Ticket** page (conductor/gate) requires both, so a stolen Ticket ID alone is useless |
| Prevent **incorrect pricing** | Fare is **always calculated on the server** (`route fare × seats`). Any price sent by the browser is ignored — tampering cannot change the amount |
| Handle **high traffic** by dynamically provisioning servers | Stateless app + `/health` endpoint behind an AWS Application Load Balancer and Auto Scaling Group that adds/removes EC2 instances based on CPU/requests (architecture below) |
| **Scalability & reliability** over traditional sites | Stateless instances (any instance can serve any request), atomic booking transactions (no overbooking under concurrency), health checks with automatic replacement of unhealthy instances, managed database (RDS) in production |
| Test & deploy for seamless booking | Automated test suite (`tests/test_app.py`) + Docker deployment; booking flow is 3 clicks: search → book → confirmation with ticket ID |

## Features

- **Routes list** with source, destination, departure/arrival time, fare and
  live seats-available per date; search by from/to/date
- **Book ticket** — passenger name, phone, date, seats (1–10); server-side fare
- **Overbooking prevention** — availability check + insert run inside a
  `BEGIN IMMEDIATE` transaction, so two users racing for the last seats
  cannot both succeed
- **Confirmation** with unique Ticket ID (e.g. `BP-1A2B3C4D`) + verification code
- **Retrieve booking** (Ticket ID + phone) and **cancel booking**
  (Ticket ID + verification code; seats are restored automatically)
- **Verify ticket** page for conductors: VALID / CANCELLED / INVALID
- **JSON API**: `GET /api/routes?date=YYYY-MM-DD`, `GET /health`

## Architecture (AWS, auto-scaling)

```mermaid
flowchart LR
    U[Passenger / Conductor] --> ALB[Application Load Balancer]
    ALB --> ASG[Auto Scaling Group<br/>2-10 EC2 instances]
    ASG --> A1[Flask app instance]
    ASG --> A2[Flask app instance]
    ASG --> A3[Flask app instance<br/>added under load]
    A1 --> DB[(Amazon RDS<br/>managed database)]
    A2 --> DB
    A3 --> DB
    CW[CloudWatch alarms<br/>CPU / request count] --> ASG
    ALB -. health check /health .-> A1
```

- **Stateless design:** the app keeps no session data in memory; all state is
  in the database. Any instance can handle any request, so instances can be
  added/removed freely — this is what makes dynamic provisioning possible.
- **Dynamic provisioning:** CloudWatch alarms (e.g. average CPU > 60% for
  5 min, or ALB requests/target > threshold) trigger the Auto Scaling Group
  to launch extra EC2 instances; when traffic falls, it scales back in.
- **Reliability:** the ALB health-checks `GET /health` on every instance and
  stops sending traffic to unhealthy ones; Auto Scaling replaces them.
- **Database:** SQLite is used locally/for the demo. In production the same
  schema moves to **Amazon RDS** (MySQL/PostgreSQL) so all app instances
  share one highly-available database. (Only the connection layer changes;
  booking logic and transactions stay the same.)

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py
# open http://localhost:5000
```

Or with Docker:

```bash
docker compose up --build
# open http://localhost:8000
```

## Sample booking flow

1. Open the home page → pick date, search e.g. *Shahada → Dhule* (₹120, 40 seats).
2. Click **Book** → enter name, phone, date, seats = 2 → **Confirm Booking**.
3. Confirmation shows Ticket ID `BP-XXXXXXXX`, a 6-digit verification code,
   and total fare **₹240** (calculated on the server).
4. Lost the ticket? **Retrieve Ticket** → Ticket ID + phone → full ticket again.
5. At boarding, conductor opens **Verify Ticket** → Ticket ID + code → ✅ VALID.
6. Need to cancel? Retrieve the ticket → enter verification code → **Cancel**
   (seats go back on sale immediately).

## Cloud deployment (AWS)

**Option A — Elastic Beanstalk (simplest, auto-scaling built in):**
1. Zip the project (or push to GitHub and connect the repo).
2. Elastic Beanstalk → Create application → platform *Docker* (uses the
   included `Dockerfile`) or *Python* (uses `requirements.txt`).
3. Configuration → Capacity: load-balanced, min 2 / max 10 instances;
   scaling trigger: CPU utilization > 60%.
4. Health check path: `/health`. Set `SECRET_KEY` environment variable.
5. Deploy — Beanstalk provisions the ALB + Auto Scaling Group automatically.

**Option B — EC2 + ALB + Auto Scaling Group (manual):**
1. Launch an EC2 instance, install Docker, run `docker compose up -d`.
2. Create an AMI / launch template from it.
3. Create an Application Load Balancer + target group (health check `/health`).
4. Create an Auto Scaling Group (min 2, max 10) across 2+ Availability Zones,
   attached to the target group.
5. Add a target-tracking scaling policy (CPU 60%) + CloudWatch alarms.
6. Move the database to Amazon RDS and point the app at it.

## Testing

```bash
python tests/test_app.py        # or: python -m pytest tests/ -v
```

Verified automatically:
- ✅ `/health` returns healthy
- ✅ Booking succeeds with correct **server-side fare**; a tampered client-side
  price (₹1) is ignored
- ✅ **Overbooking prevented**: filling a 36-seat bus, the next booking is rejected
- ✅ Ticket **retrieval** by ID + phone works; wrong phone finds nothing
- ✅ Ticket **verification** with correct code → VALID; **wrong code → INVALID**
- ✅ Cancellation restores seats and the ticket then verifies as CANCELLED

## Project structure

```
task-3-cloud-bus-pass-system/
├── app.py                  # Flask app: routes, booking, verify, health, API
├── templates/              # base, index, book, confirmation, retrieve, verify
├── tests/test_app.py       # automated tests (booking, fare, overbooking, verify)
├── requirements.txt        # Flask + gunicorn
├── Dockerfile              # container image with health check
├── docker-compose.yml      # local / single-server deployment
└── README.md
```

Seed data: 6 routes (Shahada–Dhule, Shahada–Nashik, Dhule–Pune,
Nashik–Mumbai, Pune–Mumbai, Shahada–Indore) are inserted automatically on
first run.
