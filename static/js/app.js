// static/js/app.js
// Single Entry für HOMARA (ohne Build-Tool, nur ES Modules)

import { initUiCore } from "./ui_core.js";
import { initThemeAuto } from "./theme_auto.js";
import { initTabs } from "./tabs.js";

import { initPomodoro } from "./pomodoro.js";
import { initTodo } from "./todo.js";
import { initFrame } from "./frame.js";
import { initNews } from "./news.js";
import { initCalendarMonth } from "./calendar_month.js";
import { initDailySignal } from "./daily_signal.js?v=5";
import { initHomeWeekTodos } from "./todo_week_home.js";
import { initRewardSystem } from "./reward.js";
import { initVoice } from "./voice.js?v=51";

// ---- Mini Logger (kannst du per localStorage abschalten) ----
// localStorage.setItem("homara_debug", "1")   => an
// localStorage.removeItem("homara_debug")     => aus
const DEBUG = localStorage.getItem("homara_debug") === "1";
const log = (...args) => DEBUG && console.log("[HOMARA]", ...args);
const VIEW_KEY = "homara_view_mode";

const MOJIBAKE_REPLACEMENTS = [
  [/\u00c3\u00a4/g, "ä"],
  [/\u00c3\u00b6/g, "ö"],
  [/\u00c3\u00bc/g, "ü"],
  [/\u00c3\u201e/g, "Ä"],
  [/\u00c3\u2013/g, "Ö"],
  [/\u00c3\u0153/g, "Ü"],
  [/\u00c3\u0178/g, "ß"],
  [/\u00c2\u00b0/g, "°"],
  [/\u00c2\u00b7/g, "·"],
  [/\u00c2/g, ""],
  [/\u00e2\u20ac\u00a6/g, "…"],
  [/\u00e2\u20ac\u201e/g, "„"],
  [/\u00e2\u20ac\u0153/g, "“"],
  [/\u00e2\u20ac\u009d/g, "”"],
  [/\u00e2\u20ac\u2122/g, "'"],
  [/\u00e2\u0153\u201C/g, "✓"],
  [/\u00e2\u0153\u2026/g, "✦"],
  [/\u00c3\u00a2\u00c2\u20ac\u00c2\u00a6/g, "…"],
  [/\u00c3\u201a/g, ""],
];

function repairMojibakeText(value) {
  if (!value || typeof value !== "string") return value;
  return MOJIBAKE_REPLACEMENTS.reduce((text, [pattern, replacement]) => {
    return text.replace(pattern, replacement);
  }, value);
}

function repairVisibleText(root = document.body) {
  if (!root) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const textNodes = [];
  while (walker.nextNode()) textNodes.push(walker.currentNode);
  textNodes.forEach((node) => {
    const clean = repairMojibakeText(node.nodeValue);
    if (clean !== node.nodeValue) node.nodeValue = clean;
  });

  root.querySelectorAll("[placeholder], [aria-label], [title]").forEach((el) => {
    ["placeholder", "aria-label", "title"].forEach((attr) => {
      if (!el.hasAttribute(attr)) return;
      const value = el.getAttribute(attr);
      const clean = repairMojibakeText(value);
      if (clean !== value) el.setAttribute(attr, clean);
    });
  });
}

function safeInit(name, fn) {
  try {
    if (typeof fn === "function") {
      fn();
      log("init ok:", name);
    } else {
      log("skip (no fn):", name);
    }
  } catch (e) {
    console.error(`[HOMARA] init failed: ${name}`, e);
  }
}

function detectViewMode() {
  const forced = new URLSearchParams(window.location.search).get("view");
  const allowed = new Set(["phone", "tablet", "desktop", "tv", "auto"]);
  if (forced && allowed.has(forced)) {
    if (forced === "auto") localStorage.removeItem(VIEW_KEY);
    else localStorage.setItem(VIEW_KEY, forced);
  }
  const saved = localStorage.getItem(VIEW_KEY);
  if (saved && allowed.has(saved) && saved !== "auto") return saved;
  const width = window.innerWidth || document.documentElement.clientWidth || 0;
  const height = window.innerHeight || document.documentElement.clientHeight || 0;
  const coarse = window.matchMedia?.("(pointer: coarse)")?.matches;
  if (width >= 1600 && height >= 850 && !coarse) return "tv";
  if (width <= 760) return "phone";
  if (width <= 1200 || coarse) return "tablet";
  return "desktop";
}

function applyResponsiveView() {
  document.body.dataset.view = detectViewMode();
}

function initResponsiveView() {
  applyResponsiveView();
  let timer = 0;
  window.addEventListener("resize", () => {
    window.clearTimeout(timer);
    timer = window.setTimeout(applyResponsiveView, 120);
  });
}

function initMobileSectionNav() {
  const nav = document.querySelector(".mobile-section-nav");
  if (!nav) return;
  const buttons = [...nav.querySelectorAll("[data-mobile-section]")];
  if (!buttons.length) return;
  const allowedSections = new Set(buttons.map((button) => button.dataset.mobileSection));

  const setActive = (section) => {
    buttons.forEach((button) => {
      const active = button.dataset.mobileSection === section;
      button.classList.toggle("active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
  };

  const selectSection = (section, { moveToTop = false } = {}) => {
    const cleanSection = allowedSections.has(section) ? section : "today";
    document.body.dataset.phoneSection = cleanSection;
    setActive(cleanSection);
    if (moveToTop && document.body.dataset.view === "phone") {
      const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      window.scrollTo({ top: 0, behavior: reducedMotion ? "auto" : "smooth" });
    }
    window.requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  };

  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      selectSection(button.dataset.mobileSection, { moveToTop: true });
    });
  });

  selectSection(document.body.dataset.phoneSection || "today");
}

document.addEventListener("DOMContentLoaded", () => {
  repairVisibleText();
  safeInit("responsive_view", initResponsiveView);
  safeInit("mobile_section_nav", initMobileSectionNav);

  // 1) Basis (Uhr/Datum/Fullscreen/DarkToggle etc.)
  safeInit("ui_core", initUiCore);
  safeInit("theme_auto", initThemeAuto);
  safeInit("reward", initRewardSystem);

  // 2) Tabs (damit Panels sauber aktiv sind)
  safeInit("tabs", initTabs);

  // 3) Content-Module (robust: jedes Modul sollte intern guarden)
  safeInit("pomodoro", initPomodoro);
  safeInit("todo", initTodo);

  safeInit("home_week_todos", initHomeWeekTodos);

  // rechte Spalte
  safeInit("frame", initFrame);
  safeInit("news", initNews);
  safeInit("calendar_month", initCalendarMonth);
  safeInit("daily_signal", initDailySignal);
  safeInit("voice", initVoice);
});
