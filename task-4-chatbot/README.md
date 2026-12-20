# Task 4 — Making a Chatbot (AI-Powered Website Chatbot)

A **retrieval-based AI chatbot** for a commercial cloud-services website
("CloudNova" demo business). It answers customer queries instantly —
pricing, services, free trial, migration, refunds, order tracking,
support timings and more — through a floating chat widget that can be
embedded into **any** website with a single script tag.

No external AI API key is needed: the model is TF-IDF + cosine
similarity implemented in pure Python (standard library only), served
by a small Flask app that deploys anywhere on the cloud.

---

## Objective → How Each Requirement Is Met

| Requirement | Implementation |
|---|---|
| Design an AI-powered chatbot (retrieval-based or generative) | **Retrieval-based** model in `chatbot.py`: TF-IDF vectors over 101 training patterns, cosine-similarity matching, confidence score per reply |
| Enable instant responses to user queries on websites | `POST /chat` JSON API answers in <1 ms of model time; widget shows a typing indicator and renders the reply immediately |
| Train the chatbot with predefined input patterns for commercial use | `intents.json` — **18 commercial intents** (pricing, services, refund, order tracking, payment, discount, support hours, contact, security, backup, upgrade, human agent…) with 5–7 patterns and 1–3 responses each |
| Integrate seamlessly with the target website interface | `static/widget.js` is a self-contained floating widget (own CSS + DOM). One `<script>` tag embeds it on any site — see [Website Integration](#website-integration-embed-on-any-site). A demo business website is served at `/` |
| Optimize and test for accuracy and user engagement | `tests/test_chatbot.py`: 35 unseen-phrasing queries → **94.3% accuracy**; confidence threshold + fallback with clickable suggested questions; suggestion chips and greeting flow for engagement. See [Optimization](#optimization) |

## Architecture

```mermaid
flowchart LR
    U[Website Visitor] --> W[Floating Chat Widget<br/>static/widget.js]
    W -->|POST /chat JSON| F[Flask App<br/>app.py]
    F --> B[Chatbot Engine<br/>chatbot.py]
    B -->|TF-IDF + cosine| I[(intents.json<br/>18 intents · 101 patterns)]
    B -->|intent + confidence<br/>or fallback + suggestions| F
    F -->|JSON response| W
    W --> U
```

## How the Retrieval Model Works

1. **Training (at startup):** every pattern in `intents.json` is tokenised,
   stop-words removed, lightly stemmed (`prices → price`), synonyms
   normalised (`cost/charges/rates → price`, `timing → hours`), and
   converted to a TF-IDF vector (smoothed IDF, log-scaled TF, L2-normalised).
2. **Inference:** the user message goes through the same pipeline and is
   compared with all 101 pattern vectors using **cosine similarity**.
3. **Decision:** the best pattern's intent wins and one of its responses is
   returned with the confidence score. If the best score is below the
   **0.30 confidence threshold**, the bot does not guess — it returns a
   fallback message plus 3 suggested questions (from the closest intents)
   as clickable chips.

**Why not scikit-learn / an LLM API?** For a fixed commercial FAQ domain,
TF-IDF retrieval is accurate, free, deterministic, works offline, has no
API-key or rate-limit risk, and cold-starts instantly on the smallest
cloud instance. The engine is ~150 lines of stdlib Python, so every step
is explainable. (A generative model would be the upgrade path for
open-ended conversation.)

## Project Structure

```
task-4-chatbot/
├── app.py               # Flask app: demo site + POST /chat + GET /health
├── chatbot.py           # TF-IDF retrieval engine (stdlib only)
├── intents.json         # Training data: 18 intents, 101 patterns
├── templates/index.html # Demo commercial website
├── static/widget.js     # Embeddable floating chat widget
├── tests/test_chatbot.py# Accuracy + fallback + API tests
├── requirements.txt     # Flask + gunicorn
├── Dockerfile           # Container deployment
└── README.md
```

## How to Run

```bash
pip install -r requirements.txt
python app.py
# Open http://127.0.0.1:5000  → click the 💬 button (bottom-right)
```

Try asking: *"What is the pricing?"*, *"Is there a free trial?"*,
*"I want a refund"*, *"Track my order"*, *"Talk to a human"*.

API directly:

```bash
curl -X POST http://127.0.0.1:5000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "how much does it cost"}'
# {"confidence": 1.0, "intent": "pricing", "response": "Plans start at ₹499/month…", "suggestions": []}
```

## Website Integration (Embed on Any Site)

Deploy this app (below), then paste **one line** before `</body>` on the
target website — WordPress, plain HTML, React, anything:

```html
<script src="https://your-chatbot-domain/static/widget.js"
        data-api-url="https://your-chatbot-domain" defer></script>
```

The widget injects its own styles, floating button and chat panel, and
calls `POST {data-api-url}/chat`. No framework or build step required on
the host site. (For cross-origin embedding, enable CORS on the Flask app,
e.g. `pip install flask-cors` and `CORS(app)`.)

## Training / Adding New Patterns

Edit `intents.json` — add patterns (ways users might ask) and responses:

```json
{"tag": "pricing",
 "patterns": ["what is the pricing", "how much does it cost"],
 "responses": ["Plans start at ₹499/month…"]}
```

Restart the app; training happens automatically at startup. Tips: add
5+ varied patterns per intent, include the key nouns users will type,
and avoid overlapping keywords between intents.

## Testing & Accuracy

```bash
python tests/test_chatbot.py     # or: pytest tests/
```

35 test queries phrased **differently** from the training patterns
(so the score measures generalisation, not memorisation), plus fallback
and API checks. Actual result:

```
Accuracy: 33/35 = 94.3%
Fallback + API checks: PASS
```

Sample: `monthly price for a server → pricing (0.858)`,
`cancel subscription refund → refund (0.655)`,
`xyzzy gibberish → fallback (0.0, with suggestions)`.

## Optimization

- **Threshold tuning:** 0.30 was chosen by testing — lower (0.15) caused
  wrong-intent guesses on vague queries; higher (0.45) pushed valid short
  queries like *"upi payment"* (0.478) towards fallback. 0.30 keeps
  precision high while the fallback chips rescue the rest.
- **Synonym + stemming layer** maps `cost/charges/rates → price` etc.,
  which fixed the most common commercial phrasing variations.
- **Known misses (2/35):** *"any demo before purchase"* (matched
  order-tracking via "purchase→order") and *"daily backup available"*
  (matched support-hours via "available"). Fix path: add patterns
  `"demo before buying"` and `"daily backup"` — exactly the
  add-patterns loop described above, then re-run the test.
- **Engagement:** greeting + starter chips on first open, typing
  indicator, suggested-question chips after every fallback, and a
  "talk to a human" escape hatch so users never hit a dead end.
- **Performance:** model inference is <1 ms; the whole app runs in
  ~50 MB RAM, so it fits free-tier / smallest cloud instances.

## Cloud Deployment

**Render (easiest):** push this folder to GitHub → Render → New Web
Service → Build: `pip install -r requirements.txt` → Start:
`gunicorn app:app --bind 0.0.0.0:$PORT`. (`app.py` already reads `PORT`.)

**AWS Elastic Beanstalk:** create a Python environment, upload this
folder as a zip, set the WSGI path to `app:app`. Health check path:
`/health`.

**AWS EC2:** launch an Ubuntu instance, then:

```bash
sudo apt update && sudo apt install -y python3-pip
pip install -r requirements.txt
gunicorn app:app --bind 0.0.0.0:5000 --workers 2   # open port 5000 in the security group
```

**Docker (any cloud):**

```bash
docker build -t chatbot .
docker run -p 5000:5000 chatbot
```

## Future Scope

- Conversation context (follow-up questions), multilingual patterns
  (Hindi/Marathi), admin panel to edit intents, analytics on fallback
  queries to discover missing intents, and a generative (LLM) fallback
  for open-ended questions.
