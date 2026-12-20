"""
Retrieval-based chatbot engine (pure Python standard library).

How it works
------------
1. Every example pattern in intents.json becomes a "document".
2. Documents are tokenised, lightly stemmed, mapped through a small
   synonym table, and converted to TF-IDF vectors.
3. A user message is vectorised the same way and compared with every
   pattern using cosine similarity.
4. The best-matching pattern's intent wins. If the best score is below
   CONFIDENCE_THRESHOLD, a fallback reply with suggested questions is
   returned instead of guessing.

Why stdlib-only? No scikit-learn / NLTK download, no API key, instant
cold-start on any small cloud instance, and identical behaviour locally
and in production. TF-IDF + cosine is exactly what heavier libraries do
for this task; the dataset is small, so a hand-rolled version is fast
(<1 ms per query) and fully transparent for learning/debugging.
"""
import json
import math
import os
import random
import re
from collections import Counter, defaultdict

CONFIDENCE_THRESHOLD = 0.30

STOPWORDS = {
    "a", "an", "the", "is", "are", "am", "i", "me", "my", "you", "your",
    "do", "does", "can", "could", "please", "to", "of", "for", "in",
    "on", "and", "or", "it", "this", "that", "what", "how", "when",
    "where", "which", "will", "be", "with", "have", "has",
}

# Normalise common commercial-support synonyms to one canonical token.
SYNONYMS = {
    "cost": "price", "costs": "price", "pricing": "price", "charges": "price",
    "charge": "price", "rates": "price", "rate": "price", "fees": "price",
    "timing": "hours", "timings": "hours", "timings.": "hours",
    "telephone": "phone", "mobile": "phone", "call": "phone",
    "buy": "order", "purchase": "order",
    "cancel": "refund", "cancellation": "refund",
    "person": "human", "agent": "human", "representative": "human",
    "slow": "down", "downtime": "down",
}


def _stem(token: str) -> str:
    """Very light suffix stripping so 'prices' ~ 'price', 'working' ~ 'work'."""
    for suffix in ("ing", "edly", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 3:
            return token[: -len(suffix)]
    return token


def tokenize(text: str) -> list:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for tok in tokens:
        tok = SYNONYMS.get(tok, tok)
        if tok in STOPWORDS:
            continue
        out.append(_stem(tok))
    return out


class Chatbot:
    """TF-IDF retrieval chatbot trained from an intents JSON file."""

    def __init__(self, intents_path=None, threshold=CONFIDENCE_THRESHOLD):
        if intents_path is None:
            intents_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "intents.json")
        with open(intents_path, encoding="utf-8") as fh:
            self.intents = json.load(fh)["intents"]
        self.threshold = threshold
        self._train()

    # ------------------------------------------------------------------
    def _train(self):
        """Build IDF table and one normalised TF-IDF vector per pattern."""
        self.patterns = []          # (tag, original_text, vector)
        docs = []
        for intent in self.intents:
            for pattern in intent["patterns"]:
                docs.append((intent["tag"], pattern, tokenize(pattern)))

        n_docs = len(docs)
        doc_freq = Counter()
        for _, _, tokens in docs:
            doc_freq.update(set(tokens))
        # Smoothed IDF: log((1+N)/(1+df)) + 1  (never zero / negative)
        self.idf = {
            term: math.log((1 + n_docs) / (1 + df)) + 1.0
            for term, df in doc_freq.items()
        }
        self.responses = {i["tag"]: i["responses"] for i in self.intents}
        # One example question per intent, used for fallback suggestions.
        self.example_question = {
            i["tag"]: i["patterns"][0].capitalize() + "?" for i in self.intents
        }
        for tag, text, tokens in docs:
            self.patterns.append((tag, text, self._vectorize(tokens)))

    def _vectorize(self, tokens) -> dict:
        if not tokens:
            return {}
        counts = Counter(tokens)
        vec = {
            term: (1 + math.log(count)) * self.idf.get(term, math.log(2) + 1.0)
            for term, count in counts.items()
        }
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {term: v / norm for term, v in vec.items()}

    # ------------------------------------------------------------------
    def predict(self, message: str) -> dict:
        """Return intent, confidence, response and suggestions for a message."""
        query_vec = self._vectorize(tokenize(message or ""))
        if not query_vec:
            return self._fallback(0.0, [])

        scored = []
        for tag, _text, vec in self.patterns:
            # Cosine similarity of two L2-normalised vectors = dot product.
            score = sum(weight * vec.get(term, 0.0) for term, weight in query_vec.items())
            scored.append((score, tag))
        scored.sort(reverse=True)

        best_score, best_tag = scored[0]
        if best_score < self.threshold:
            suggestions = []
            for score, tag in scored:
                if tag not in suggestions and score > 0:
                    suggestions.append(tag)
                if len(suggestions) == 3:
                    break
            return self._fallback(best_score, suggestions)

        return {
            "intent": best_tag,
            "confidence": round(best_score, 3),
            "response": random.choice(self.responses[best_tag]),
            "suggestions": [],
        }

    def _fallback(self, confidence: float, suggestion_tags: list) -> dict:
        if not suggestion_tags:
            suggestion_tags = ["pricing", "services", "contact"]
        suggestions = [self.example_question[t] for t in suggestion_tags]
        return {
            "intent": "fallback",
            "confidence": round(confidence, 3),
            "response": (
                "Sorry, I didn't quite understand that. "
                "You can try one of these questions, or type 'talk to a human'."
            ),
            "suggestions": suggestions,
        }
