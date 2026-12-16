let _inited = false;
let _clockTimer = null;
const THEME_OVERRIDE_KEY = "homara_theme_override";

function updateClock() {
  const el = document.getElementById("clock");
  if (!el) return;

  const now = new Date();
  el.textContent = now.toLocaleTimeString("de-DE");
}

function updateDate() {
  const el = document.getElementById("date");
  if (!el) return;

  const now = new Date();
  el.textContent = now.toLocaleDateString("de-DE", {
    weekday: "long",
    day: "2-digit",
    month: "long",
    year: "numeric"
  });
}

function applyManualNight(active) {
  document.body.classList.toggle("night", active);
  document.body.classList.toggle("dark", active);
  if (active) {
    document.body.dataset.theme = "dark";
  } else if (document.body.dataset.theme === "dark") {
    document.body.dataset.theme = "light";
  }
}

export function initUiCore() {
  if (_inited) return;
  _inited = true;

  try {
    applyManualNight(localStorage.getItem(THEME_OVERRIDE_KEY) === "night");
  } catch (_) {
    // localStorage kann in sehr restriktiven Browser-Modi blockiert sein.
  }

  // Dark mode
  document.getElementById("darkToggleBtn")
    ?.addEventListener("click", () => {
      try {
        const active = localStorage.getItem(THEME_OVERRIDE_KEY) === "night";
        if (active) {
          localStorage.removeItem(THEME_OVERRIDE_KEY);
          applyManualNight(false);
        } else {
          localStorage.setItem(THEME_OVERRIDE_KEY, "night");
          applyManualNight(true);
        }
      } catch (_) {
        document.body.classList.toggle("night");
        document.body.classList.toggle("dark");
      }
      document.dispatchEvent(new CustomEvent("homara:theme-refresh"));
    });

  // Fullscreen
  document.getElementById("fullScreenBtn")
    ?.addEventListener("click", async () => {
      try {
        if (!document.fullscreenElement) {
          await document.documentElement.requestFullscreen();
        } else {
          await document.exitFullscreen();
        }
      } catch (e) {
        console.log("Fullscreen nicht verfügbar:", e);
      }
    });

  updateClock();
  updateDate();

  if (!_clockTimer) {
    _clockTimer = setInterval(updateClock, 1000);
  }
}
