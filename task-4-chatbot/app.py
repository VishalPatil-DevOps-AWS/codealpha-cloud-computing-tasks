"""
Flask web app: demo website + instant-response chatbot API.

Run locally:   python app.py            -> http://127.0.0.1:5000
Production:    gunicorn app:app         (see README / Dockerfile)

Endpoints
---------
GET  /          Demo commercial website with the floating chat widget
POST /chat      {"message": "..."} -> {"response", "intent",
                "confidence", "suggestions"}   (instant JSON reply)
GET  /health    {"status": "ok", "intents": N}  (cloud health checks)
"""
import os

from flask import Flask, jsonify, render_template, request

from chatbot import Chatbot

app = Flask(__name__)
bot = Chatbot()  # trained once at startup from intents.json


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/chat")
def chat():
    data = request.get_json(silent=True) or {}
    message = str(data.get("message", "")).strip()
    if not message:
        return jsonify(error="message is required"), 400
    if len(message) > 500:
        return jsonify(error="message too long (max 500 characters)"), 400
    return jsonify(bot.predict(message))


@app.get("/health")
def health():
    return jsonify(status="ok", intents=len(bot.intents), patterns=len(bot.patterns))


if __name__ == "__main__":
    # PORT env var is what Render / Elastic Beanstalk / EC2 setups inject.
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
