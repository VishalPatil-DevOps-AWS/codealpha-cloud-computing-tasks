# CodeAlpha Cloud Computing Internship — Tasks

This repository contains all four assigned tasks for the **CodeAlpha Cloud
Computing Internship** (20 Nov – 20 Dec 2026). Each task is a complete,
working, locally tested web application with its own README, architecture
diagram, test suite, Dockerfile, and cloud deployment guide.

## Tasks

| # | Task | What it does | Key concepts |
|---|------|--------------|--------------|
| 1 | [Data Redundancy Removal System](task-1-data-redundancy-removal-system/) | Classifies incoming data as UNIQUE / REDUNDANT / FALSE POSITIVE and appends only unique, verified records | SHA-256 hashing, fuzzy matching, validation, DB unique constraints, AWS RDS-ready |
| 2 | [Detecting Data Leaks Using SQL Injection](task-2-sql-injection-data-leak-detection/) | Double-layer security system that detects and blocks SQL injection attacks and logs every attempt | AES-256-GCM encryption, parameterized queries, capability codes, audit logging |
| 3 | [Cloud-Based Bus Pass System](task-3-cloud-bus-pass-system/) | Online bus ticket/pass booking with server-side pricing, overbooking prevention, and ticket verification | Stateless design, ALB + Auto Scaling, RDS, Docker, health checks |
| 4 | [Making a Chatbot](task-4-chatbot/) | Retrieval-based AI chatbot with a floating website widget and instant-response API | TF-IDF + cosine similarity, intent patterns, confidence threshold, embeddable widget |

## Tech stack

- **Python + Flask** for all four applications
- **SQLite** locally, designed to swap to a cloud database (AWS RDS) via
  environment variables with no code change
- **Docker** for containerised deployment on AWS EC2 / Elastic Beanstalk
- **HTML/CSS/JavaScript** front ends (no build step)

## How to run any task

```bash
cd task-1-data-redundancy-removal-system   # or any other task folder
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py                   # open http://127.0.0.1:5000
```

Each task folder's README has the exact run steps, sample test cases, and
AWS deployment instructions for that task.

## Testing

Every task ships with an automated test suite that was run and passed:

| Task | Test command | Result |
|------|--------------|--------|
| 1 | `python test_app.py` | 7/7 tests passed |
| 2 | `python -m unittest -v test_app.py` | 6/6 tests passed |
| 3 | `python tests/test_app.py` | 5/5 tests passed |
| 4 | `python tests/test_chatbot.py` | 94.3% intent accuracy (33/35) |

## Repository structure

```
codealpha-cloud-computing-tasks/
├── task-1-data-redundancy-removal-system/
├── task-2-sql-injection-data-leak-detection/
├── task-3-cloud-bus-pass-system/
└── task-4-chatbot/
```
