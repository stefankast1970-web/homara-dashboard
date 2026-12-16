let rewardRoot = null;
let rewardTimer = null;

export function initRewardSystem() {
  if (rewardRoot) return;

  rewardRoot = document.createElement("div");
  rewardRoot.className = "reward-toast hidden";
  rewardRoot.setAttribute("role", "status");
  rewardRoot.setAttribute("aria-live", "polite");
  document.body.appendChild(rewardRoot);

  document.addEventListener("homara:reward", (event) => {
    showReward(event.detail || {});
  });
}

export function triggerReward(detail = {}) {
  document.dispatchEvent(new CustomEvent("homara:reward", { detail }));
}

function showReward(detail) {
  initRewardSystem();

  const title = detail.title || "Geschafft";
  const text = detail.text || "Aufgabe abgeschlossen. Belohnung freigeschaltet.";

  rewardRoot.innerHTML = `
    <div class="reward-toast-title">${escapeHtml(title)}</div>
    <div class="reward-toast-text">${escapeHtml(text)}</div>
  `;
  rewardRoot.classList.remove("hidden");
  rewardRoot.classList.add("is-visible");

  window.clearTimeout(rewardTimer);
  rewardTimer = window.setTimeout(() => {
    rewardRoot.classList.remove("is-visible");
    rewardRoot.classList.add("hidden");
  }, 3200);
}

function escapeHtml(s) {
  return String(s || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
