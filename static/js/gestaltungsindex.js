import { initUiCore } from "./ui_core.js";
import { initThemeAuto } from "./theme_auto.js";
import { initDailySignal } from "./daily_signal.js?v=3";

function safeInit(name, fn) {
  try {
    if (typeof fn === "function") fn();
  } catch (e) {
    console.error(`[HOMARA] init failed: ${name}`, e);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  safeInit("ui_core", initUiCore);
  safeInit("theme_auto", initThemeAuto);
  safeInit("daily_signal", initDailySignal);
});
