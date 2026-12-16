const KEY = "dashboard_active_tab";
let _inited = false;

function activate(tabId) {
  if (!tabId) return;

  document.querySelectorAll(".tab-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabId);
  });

  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === tabId);
  });

  localStorage.setItem(KEY, tabId);

  // Optional: Event für andere Module
  document.dispatchEvent(
    new CustomEvent("homara:tabchange", { detail: { tabId } })
  );
}

export function initTabs() {
  const buttons = document.querySelectorAll(".tab-btn");
  if (!buttons.length) return;   // Guard
  if (_inited) return;           // Mehrfach-Init verhindern
  _inited = true;

  buttons.forEach((b) =>
    b.addEventListener("click", () => activate(b.dataset.tab))
  );

  const saved = localStorage.getItem(KEY);
  activate(saved || "tab-pomo");

  document.addEventListener("homara:activate-tab", (e) => {
    activate(e.detail?.tabId);
  });
}
