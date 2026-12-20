"""Tests / demo verification for Task 2. Run: python -m unittest -v test_app.py"""
import os
import sqlite3
import tempfile
import unittest

os.environ.setdefault("ADMIN_SECRET", "test-admin-secret")

from app import create_app  # noqa: E402


class SecurityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        self.tmp.close()
        self.db_path = self.tmp.name
        self.client = create_app(self.db_path).test_client()
        r = self.client.post("/register", data={
            "username": "alice", "email": "alice@example.com",
            "phone": "+91-9000000001", "secret_note": "top-secret-note",
            "password": "correct-horse"})
        assert r.status_code == 200, r.data

    def tearDown(self):
        os.unlink(self.db_path)

    def raw(self, sql, args=()):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(sql, args).fetchall()
        conn.close()
        return rows

    # 1. Normal flow works
    def test_normal_search_and_login(self):
        r = self.client.get("/api/search", query_string={"q": "alice"})
        self.assertEqual(r.status_code, 200)
        results = r.get_json()["results"]
        self.assertEqual(results[0]["username"], "alice")
        self.assertNotIn("alice@example.com", r.get_data(as_text=True))  # masked
        r = self.client.post("/login", data={"username": "alice", "password": "correct-horse"})
        self.assertEqual(r.status_code, 200)
        r = self.client.post("/login", data={"username": "alice", "password": "wrong"})
        self.assertEqual(r.status_code, 401)

    def test_apostrophe_name_not_blocked(self):  # false-positive check
        r = self.client.get("/api/search", query_string={"q": "O'Brien"})
        self.assertEqual(r.status_code, 200)

    # 2. SQL injection blocked + logged, table survives
    def test_sqli_payloads_blocked_and_logged(self):
        payloads = ["' OR '1'='1", "' OR 1=1 --", "admin' --",
                    "' UNION SELECT username, password_hash FROM users --",
                    "'; DROP TABLE users; --",
                    "' AND SLEEP(5) --"]
        for p in payloads:
            r = self.client.get("/api/search", query_string={"q": p})
            self.assertEqual(r.status_code, 400, p)
        # login bypass attempt also blocked
        r = self.client.post("/login", data={"username": "' OR '1'='1", "password": "x"})
        self.assertEqual(r.status_code, 400)
        blocked = self.raw("SELECT * FROM audit_log WHERE action='BLOCKED'")
        self.assertGreaterEqual(len(blocked), len(payloads) + 1)
        self.assertTrue(all(b["payload_type"] and b["ts"] and b["endpoint"] for b in blocked))
        # data intact after DROP attempt
        self.assertEqual(len(self.raw("SELECT * FROM users")), 1)

    # 3. Sensitive fields encrypted at rest, password hashed
    def test_encryption_at_rest(self):
        row = self.raw("SELECT * FROM users WHERE username='alice'")[0]
        for col, plain in [("email_enc", "alice@example.com"),
                           ("phone_enc", "+91-9000000001"),
                           ("secret_note_enc", "top-secret-note")]:
            self.assertNotIn(plain, row[col])
            self.assertNotEqual(row[col], plain)
        self.assertTrue(row["password_hash"].startswith("pbkdf2_sha256$"))
        self.assertNotIn("correct-horse", row["password_hash"])

    # 4. Capability code required for decrypted data
    def test_capability_code_flow(self):
        # no code -> denied + logged
        r = self.client.post("/admin/view-decrypted",
                             data={"username": "alice", "capability_code": ""})
        self.assertEqual(r.status_code, 403)
        # wrong admin secret -> no code issued
        r = self.client.post("/capability", data={"admin_secret": "nope"})
        self.assertEqual(r.status_code, 403)
        # correct secret -> code (JSON), stored only as hash
        r = self.client.post("/capability", data={"admin_secret": "test-admin-secret"},
                             headers={"Accept": "application/json"})
        # form post returns HTML unless json request; parse code from DB-independent path:
        if r.is_json:
            code = r.get_json()["capability_code"]
        else:
            import re
            code = re.search(r"code\.big|class='big'>([^<]+)<", r.get_data(as_text=True)).group(1)
        stored = self.raw("SELECT code_hash FROM capability_codes")[0]["code_hash"]
        self.assertNotEqual(stored, code)
        # valid code -> decrypted data
        r = self.client.post("/admin/view-decrypted",
                             data={"username": "alice", "capability_code": code})
        self.assertEqual(r.status_code, 200)
        self.assertIn("alice@example.com", r.get_data(as_text=True))
        # reuse -> denied (single-use)
        r = self.client.post("/admin/view-decrypted",
                             data={"username": "alice", "capability_code": code})
        self.assertEqual(r.status_code, 403)
        denied = self.raw("SELECT * FROM audit_log WHERE action='DENIED'")
        self.assertGreaterEqual(len(denied), 3)

    def test_dashboard_and_health(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.client.get("/api/search", query_string={"q": "' OR 1=1 --"})
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 200)
        self.assertIn("BLOCKED", r.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
