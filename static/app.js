const API_BASE = "http://localhost:8000";

const chatWindow = document.getElementById("chatWindow");
const messageInput = document.getElementById("messageInput");
const sendBtn = document.getElementById("sendBtn");
const modeSelect = document.getElementById("modeSelect");
const userIdInput = document.getElementById("userId");
const brainSvg = document.getElementById("brainSvg");
const brainStats = document.getElementById("brainStats");
const openInspectorBtn = document.getElementById("openInspectorBtn");

function addMessage(text, who) {
  const div = document.createElement("div");
  div.className = `message ${who}`;
  div.textContent = text;
  chatWindow.appendChild(div);
  chatWindow.scrollTop = chatWindow.scrollHeight;
}

async function sendMessage() {
  const text = messageInput.value.trim();
  if (!text) return;
  const userId = userIdInput.value || "demo-user-1";

  addMessage(text, "user");
  messageInput.value = "";

  const payload = { user_id: userId, message: text };

  try {
    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    addMessage(data.reply, "bot");
    renderBrain(data.memories);
  } catch (err) {
    console.error(err);
    addMessage("Error: backend not reachable.", "bot");
  }
}

function renderBrain(memories) {
  brainSvg.innerHTML = "";
  const w = brainSvg.clientWidth || 320;
  const h = brainSvg.clientHeight || 240;

  const padding = 24;

  let high = 0,
    med = 0,
    low = 0;

  memories.forEach((m, idx) => {
    if (m.importance === "high") high++;
    else if (m.importance === "medium") med++;
    else low++;

    // simple fake positions: spread by index
    const cx = padding + ((idx * 50) % (w - padding * 2));
    const cy = padding + ((idx * 35) % (h - padding * 2));

    let color = "#4fc3f7";
    if (m.importance === "high") color = "#00e676";
    else if (m.importance === "low") color = "#9e9e9e";

    const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    circle.setAttribute("cx", cx);
    circle.setAttribute("cy", cy);
    circle.setAttribute("r", 6);
    circle.setAttribute("fill", color);
    circle.setAttribute("opacity", 0.9);
    brainSvg.appendChild(circle);
  });

  brainStats.textContent = `Total memories: ${memories.length} | High: ${high} | Medium: ${med} | Low: ${low}`;
}

async function loadMode() {
  try {
    const res = await fetch(`${API_BASE}/mode`);
    const data = await res.json();
    modeSelect.value = data.mode;
  } catch (e) {
    console.error(e);
  }
}

async function changeMode() {
  try {
    const res = await fetch(`${API_BASE}/mode`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: modeSelect.value }),
    });
    const data = await res.json();
    addMessage(`Memory mode changed to ${data.mode}.`, "bot");
  } catch (e) {
    console.error(e);
  }
}

// open Memory Inspector in new tab
openInspectorBtn.addEventListener("click", () => {
  const uid = encodeURIComponent(userIdInput.value || "demo-user-1");
  window.open(`memories.html?user=${uid}`, "_blank");
});

sendBtn.addEventListener("click", sendMessage);
messageInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") sendMessage();
});
modeSelect.addEventListener("change", changeMode);

window.addEventListener("load", () => {
  loadMode();
  addMessage(
    "Hi! I'm your selective‑amnesia bot. I remember only important things and forget the rest over time.",
    "bot"
  );
});
