const API_BASE = "http://localhost:8000";

const userInput = document.getElementById("inspectorUserId");
const refreshBtn = document.getElementById("refreshBtn");
const tbody = document.getElementById("memTableBody");

async function loadMemories() {
  const userId = userInput.value || "demo-user-1";
  try {
    const res = await fetch(`${API_BASE}/memories/${userId}`);
    const data = await res.json();
    tbody.innerHTML = "";
    data
      .sort((a, b) => new Date(a.created_at) - new Date(b.created_at))
      .forEach((m) => {
        const tr = document.createElement("tr");
        const badgeClass =
          m.importance === "high"
            ? "badge-high"
            : m.importance === "medium"
            ? "badge-medium"
            : "badge-low";
        tr.innerHTML = `
          <td>${m.id}</td>
          <td>${m.text}</td>
          <td class="${badgeClass}">${m.importance}</td>
          <td>${new Date(m.created_at).toLocaleTimeString()}</td>
          <td><button onclick="eraseMemory('${m.id}')">Erase</button></td>
        `;
        tbody.appendChild(tr);
      });
  } catch (e) {
    console.error(e);
  }
}

async function eraseMemory(id) {
  try {
    await fetch(`${API_BASE}/memories/${id}`, { method: "DELETE" });
    loadMemories();
  } catch (e) {
    console.error(e);
  }
}

// read ?user=... from URL
(function initFromQuery() {
  const params = new URLSearchParams(window.location.search);
  const u = params.get("user");
  if (u) userInput.value = u;
})();

refreshBtn.addEventListener("click", loadMemories);
window.addEventListener("load", loadMemories);
