let _inited = false;
let _timer = null;
const THEME_OVERRIDE_KEY = "homara_theme_override";

// Minuten für Übergänge
const TWILIGHT_MIN = 35; // "golden hour" Fenster
const TWILIGHT_MS = TWILIGHT_MIN * 60 * 1000;

function getWeather() {
  const el = document.getElementById("weatherData");
  if (!el) return null;
  try {
    return JSON.parse(el.textContent || "{}");
  } catch (_) {
    return null;
  }
}

function getThemeOverride() {
  try {
    const value = localStorage.getItem(THEME_OVERRIDE_KEY);
    return ["day", "dawn", "dusk", "night"].includes(value) ? value : null;
  } catch (_) {
    return null;
  }
}

function setTheme(mode) {
  const b = document.body;

  b.classList.remove("day", "dawn", "dusk", "night");
  b.classList.add(mode);

  const isDark = mode === "night" || mode === "dusk";
  b.classList.toggle("dark", isDark);
  b.dataset.theme = isDark ? "dark" : "light";
}

function computeMode(w) {
  if (!w || w.error) return null;
  if (!w.sunrise || !w.sunset) return null;

  // sunrise/sunset sind UTC seconds. tz ist Offset seconds der Stadt.
  const nowUtcMs = Date.now();
  const tzMs = (w.tz || 0) * 1000;

  // Stadtzeit in ms
  const nowCityMs = nowUtcMs + tzMs;

  const sunriseCityMs = (w.sunrise * 1000) + tzMs;
  const sunsetCityMs  = (w.sunset  * 1000) + tzMs;

  const dawnStart = sunriseCityMs - TWILIGHT_MS;
  const dawnEnd   = sunriseCityMs + TWILIGHT_MS;
  const duskStart = sunsetCityMs  - TWILIGHT_MS;
  const duskEnd   = sunsetCityMs  + TWILIGHT_MS;

  if (nowCityMs >= dawnStart && nowCityMs <= dawnEnd) return "dawn";
  if (nowCityMs >= duskStart && nowCityMs <= duskEnd) return "dusk";

  // Nacht über Mitternacht
  if (nowCityMs > duskEnd || nowCityMs < dawnStart) return "night";

  return "day";
}

function tick() {
  const override = getThemeOverride();
  if (override) {
    setTheme(override);
    return;
  }

  const w = getWeather();
  const mode = computeMode(w);
  if (mode) setTheme(mode);
}

export function initThemeAuto() {
  // Guard: wenn weatherData nicht da ist, still aussteigen
  if (!document.getElementById("weatherData")) return;

  if (_inited) return;
  _inited = true;

  tick();

  if (!_timer) {
    _timer = setInterval(tick, 60 * 1000); // 1x/Minute reicht
  }

  window.addEventListener("storage", (event) => {
    if (event.key === THEME_OVERRIDE_KEY) tick();
  });
  document.addEventListener("homara:theme-refresh", tick);
}
