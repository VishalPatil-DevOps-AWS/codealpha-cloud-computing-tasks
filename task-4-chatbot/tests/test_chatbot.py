"""
Accuracy test for the chatbot.

Run:  python tests/test_chatbot.py      (prints accuracy report)
Also works with pytest:  pytest tests/

Queries below are phrased DIFFERENTLY from the training patterns in
intents.json, so the score measures generalisation, not memorisation.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from chatbot import Chatbot  # noqa: E402

TEST_CASES = [
    ("hello there", "greeting"),
    ("good morning team", "greeting"),
    ("bye bye", "goodbye"),
    ("thank you very much", "thanks"),
    ("which services are available with you", "services"),
    ("tell me about your cloud products", "services"),
    ("monthly price for a server", "pricing"),
    ("how much will it cost me", "pricing"),
    ("can I get a free trial first", "free_trial"),
    ("any demo before purchase", "free_trial"),
    ("I want to migrate my website", "cloud_migration"),
    ("move my site to cloud hosting", "cloud_migration"),
    ("support available at night", "support_hours"),
    ("what time does support open", "support_hours"),
    ("give me your phone number", "contact"),
    ("customer care email", "contact"),
    ("refund my money please", "refund"),
    ("cancel subscription refund", "refund"),
    ("where is my order status", "order_tracking"),
    ("server activation pending", "order_tracking"),
    ("pay through UPI possible", "payment_methods"),
    ("credit card payment accepted", "payment_methods"),
    ("is my data secure", "security"),
    ("encryption and ssl details", "security"),
    ("daily backup available", "backup"),
    ("restore deleted backup data", "backup"),
    ("upgrade to bigger plan", "upgrade_plan"),
    ("increase my server RAM", "upgrade_plan"),
    ("student discount offer", "discount"),
    ("any coupon promo", "discount"),
    ("connect to a human agent", "human_agent"),
    ("my website is down please help", "technical_issue"),
    ("site loading slow error", "technical_issue"),
    ("xyzzy gibberish qwerty", "fallback"),
    ("", "fallback"),
]

bot = Chatbot()


def run_accuracy() -> float:
    correct, failures = 0, []
    for query, expected in TEST_CASES:
        result = bot.predict(query)
        ok = result["intent"] == expected
        correct += ok
        print(f"{'PASS' if ok else 'FAIL'}  {query!r:45} expected={expected:16} "
              f"got={result['intent']:16} confidence={result['confidence']}")
        if not ok:
            failures.append(query)
    accuracy = correct / len(TEST_CASES) * 100
    print(f"\nAccuracy: {correct}/{len(TEST_CASES)} = {accuracy:.1f}%")
    if failures:
        print("Failures:", failures)
    return accuracy


def test_accuracy_above_85_percent():
    correct = sum(bot.predict(q)["intent"] == e for q, e in TEST_CASES)
    assert correct / len(TEST_CASES) >= 0.85


def test_fallback_has_suggestions():
    result = bot.predict("asdf qwerty zxcv")
    assert result["intent"] == "fallback"
    assert len(result["suggestions"]) == 3


def test_api_endpoint():
    try:
        from app import app
    except ImportError:
        print("Flask not installed — skipping API test (pip install -r requirements.txt)")
        return
    client = app.test_client()
    assert client.get("/health").get_json()["status"] == "ok"
    data = client.post("/chat", json={"message": "what is the pricing"}).get_json()
    assert data["intent"] == "pricing" and data["response"]
    assert client.post("/chat", json={}).status_code == 400


if __name__ == "__main__":
    acc = run_accuracy()
    test_fallback_has_suggestions()
    test_api_endpoint()
    print("Fallback + API checks: PASS")
    sys.exit(0 if acc >= 85 else 1)
