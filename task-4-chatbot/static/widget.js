/* CloudNova chat widget — embed on ANY website with one script tag:
 *
 *   <script src="https://your-chatbot-domain/static/widget.js"
 *           data-api-url="https://your-chatbot-domain" defer></script>
 *
 * It injects its own styles + floating button + chat panel, and talks
 * to POST {data-api-url}/chat. No framework, no build step.
 */
(function () {
  "use strict";
  var script = document.currentScript;
  var API = (script && script.getAttribute("data-api-url")) || "";

  var css = `
  #cn-btn{position:fixed;right:20px;bottom:20px;width:58px;height:58px;border:none;
    border-radius:50%;background:#2563eb;color:#fff;font-size:26px;cursor:pointer;
    box-shadow:0 6px 20px rgba(0,0,0,.25);z-index:9999}
  #cn-panel{position:fixed;right:20px;bottom:90px;width:min(360px,92vw);height:500px;
    max-height:75vh;background:#fff;border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.28);
    display:none;flex-direction:column;overflow:hidden;z-index:9999;
    font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
  #cn-panel.open{display:flex}
  #cn-head{background:#2563eb;color:#fff;padding:14px 16px}
  #cn-head b{display:block;font-size:16px}#cn-head span{font-size:12px;opacity:.9}
  #cn-msgs{flex:1;overflow-y:auto;padding:14px;background:#f4f6fb}
  .cn-msg{max-width:82%;padding:9px 12px;border-radius:14px;margin:6px 0;
    font-size:14px;line-height:1.45;white-space:pre-wrap;word-wrap:break-word}
  .cn-bot{background:#fff;border:1px solid #e2e8f0;border-bottom-left-radius:4px}
  .cn-user{background:#2563eb;color:#fff;margin-left:auto;border-bottom-right-radius:4px}
  .cn-chips{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0}
  .cn-chip{border:1px solid #2563eb;color:#2563eb;background:#fff;border-radius:999px;
    padding:5px 11px;font-size:12px;cursor:pointer}
  .cn-chip:hover{background:#2563eb;color:#fff}
  #cn-form{display:flex;gap:8px;padding:10px;border-top:1px solid #e2e8f0;background:#fff}
  #cn-input{flex:1;border:1px solid #cbd5e1;border-radius:999px;padding:10px 14px;
    font-size:14px;outline:none}
  #cn-send{border:none;background:#2563eb;color:#fff;border-radius:999px;
    padding:10px 18px;cursor:pointer;font-size:14px}
  .cn-typing{color:#64748b;font-style:italic}`;
  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var btn = document.createElement("button");
  btn.id = "cn-btn"; btn.textContent = "💬"; btn.title = "Chat with us";
  var panel = document.createElement("div");
  panel.id = "cn-panel";
  panel.innerHTML =
    '<div id="cn-head"><b>CloudNova Assistant</b><span>● Online — replies instantly</span></div>' +
    '<div id="cn-msgs"></div>' +
    '<form id="cn-form"><input id="cn-input" placeholder="Ask about pricing, services…" autocomplete="off">' +
    '<button id="cn-send" type="submit">Send</button></form>';
  document.body.appendChild(btn);
  document.body.appendChild(panel);

  var msgs = panel.querySelector("#cn-msgs");
  var input = panel.querySelector("#cn-input");
  var greeted = false;

  function addMsg(text, who) {
    var d = document.createElement("div");
    d.className = "cn-msg " + (who === "user" ? "cn-user" : "cn-bot");
    d.textContent = text;
    msgs.appendChild(d);
    msgs.scrollTop = msgs.scrollHeight;
    return d;
  }
  function addChips(questions) {
    var wrap = document.createElement("div");
    wrap.className = "cn-chips";
    questions.forEach(function (q) {
      var c = document.createElement("button");
      c.className = "cn-chip"; c.textContent = q;
      c.onclick = function () { send(q); };
      wrap.appendChild(c);
    });
    msgs.appendChild(wrap);
    msgs.scrollTop = msgs.scrollHeight;
  }
  function send(text) {
    text = (text || "").trim();
    if (!text) return;
    addMsg(text, "user");
    input.value = "";
    var typing = addMsg("Typing…", "bot");
    typing.classList.add("cn-typing");
    fetch(API + "/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: text }),
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        typing.remove();
        addMsg(data.response || "Sorry, something went wrong.", "bot");
        if (data.suggestions && data.suggestions.length) addChips(data.suggestions);
      })
      .catch(function () {
        typing.remove();
        addMsg("Network error — please check your connection and try again.", "bot");
      });
  }

  btn.onclick = function () {
    panel.classList.toggle("open");
    if (panel.classList.contains("open")) {
      input.focus();
      if (!greeted) {
        greeted = true;
        addMsg("Hello! 👋 I'm the CloudNova assistant. How can I help you today?", "bot");
        addChips(["What is the pricing?", "What services do you offer?", "Is there a free trial?"]);
      }
    }
  };
  panel.querySelector("#cn-form").onsubmit = function (e) {
    e.preventDefault();
    send(input.value);
  };
})();
