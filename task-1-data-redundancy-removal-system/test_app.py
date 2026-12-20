"""
Automated tests / demo for the Data Redundancy Removal System.
Run:  python test_app.py        (also works with: pytest test_app.py)
Uses a throwaway SQLite database - your real data is untouched.
"""
import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(
    tempfile.mkdtemp(), "test.db")

import app as app_module  # noqa: E402

add = app_module.add_record

BASE = {"name": "Aarav Sharma", "email": "aarav.sharma@example.com",
        "phone": "9876543210", "city": "Pune"}


def test_unique_record_is_added():
    result = add(BASE)
    assert result["status"] == "UNIQUE", result


def test_exact_duplicate_is_blocked():
    # Same data, different casing/spacing/phone format -> still redundant
    result = add({"name": "  aarav   SHARMA ",
                  "email": "AARAV.SHARMA@example.com",
                  "phone": "+91 98765 43210", "city": "pune"})
    assert result["status"] == "REDUNDANT", result


def test_same_email_key_is_blocked():
    result = add({"name": "A Sharma", "email": "aarav.sharma@example.com",
                  "phone": "9000000001", "city": "Delhi"})
    assert result["status"] == "REDUNDANT", result


def test_near_duplicate_typo_is_blocked():
    # Similar name + same city + email differs by one character (typo)
    result = add({"name": "Aarav Sharm", "email": "aarav.sharm@example.com",
                  "phone": "9000000002", "city": "Pune"})
    assert result["status"] == "REDUNDANT", result


def test_false_positive_is_allowed():
    # Similar name + same city, but email AND phone clearly different
    result = add({"name": "Aarav Sharma", "email": "aarav.s99@example.org",
                  "phone": "8765432109", "city": "Pune"})
    assert result["status"] == "FALSE_POSITIVE", result


def test_invalid_data_is_rejected():
    result = add({"name": "X", "email": "not-an-email",
                  "phone": "123", "city": "Pune"})
    assert result["status"] == "INVALID", result


def test_web_ui_and_api():
    client = app_module.app.test_client()
    assert client.get("/").status_code == 200
    data = client.get("/api/records").get_json()
    assert data["stats"]["total_records"] == 2          # unique + false positive
    assert data["stats"]["duplicates_blocked"] == 3
    assert data["stats"]["false_positives_allowed"] == 1
    check = client.post("/api/check", json=BASE).get_json()
    assert check["status"] == "REDUNDANT", check


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    # Keep a logical order (unique first) regardless of alphabetical sorting
    order = ["test_unique_record_is_added", "test_exact_duplicate_is_blocked",
             "test_same_email_key_is_blocked", "test_near_duplicate_typo_is_blocked",
             "test_false_positive_is_allowed", "test_invalid_data_is_rejected",
             "test_web_ui_and_api"]
    tests = [globals()[name] for name in order]
    for test in tests:
        test()
        print(f"PASS  {test.__name__}")
    print(f"\nAll {len(tests)} tests passed ✔")
