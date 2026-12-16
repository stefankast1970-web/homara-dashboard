const KEY = "pomo_state_v1";
const FOCUS_KEY = "homara_pomo_focus_todo";

let totalSec = 25 * 60;
let remainingSec = totalSec;
let running = false;
let mode = "Fokus"; // Fokus | Pause | Long Break
let tickTimer = null;
let endAt = null; // timestamp ms
let activeSession = null;

let _inited = false;

const elTime = () => document.getElementById("pomoTime");
const elTitle = () => document.getElementById("pomoTitle");
const elHint = () => document.getElementById("pomoHint");
const elFocusTask = () => document.getElementById("pomoFocusTask");
const btnStart = () => document.getElementById("pomoStartBtn");
const btnReset = () => document.getElementById("pomoResetBtn");

function fmt(sec) {
  sec = Math.max(0, Math.floor(sec));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
}

function setModeByPreset(min) {
  if (min === 25) mode = "Fokus";
  else if (min === 5) mode = "Pause";
  else mode = "Long Break";
}

function updateUI() {
  if (elTime()) elTime().textContent = fmt(remainingSec);
  if (elTitle()) elTitle().textContent = mode;

  const hint =
    mode === "Fokus" ? "Fokuszeit" :
    mode === "Pause" ? "Kurzpause" : "Längere Pause";

  if (elHint()) elHint().textContent = `${Math.round(totalSec / 60)} min ${hint}`;
  if (btnStart()) btnStart().textContent = running ? "Pause" : "Start";

  document.body.classList.toggle("pomo-running", running);
}

function updateFocusTask() {
  const el = elFocusTask();
  if (!el) return;

  try {
    const raw = localStorage.getItem(FOCUS_KEY);
    const focus = raw ? JSON.parse(raw) : null;
    const text = focus?.text ? String(focus.text).trim() : "";
    const project = focus?.project ? String(focus.project).trim() : "";

    if (!text) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }

    el.classList.remove("hidden");
    el.textContent = project ? `${project} · ${text}` : text;
  } catch (_) {
    el.classList.add("hidden");
    el.textContent = "";
  }
}

function getFocusTodo() {
  try {
    const raw = localStorage.getItem(FOCUS_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (_) {
    return null;
  }
}

function startTodoSession() {
  const focus = getFocusTodo();
  if (mode !== "Fokus" || !focus?.id) return;

  activeSession = {
    todoId: Number(focus.id),
    startedAt: Date.now(),
    plannedMinutes: Math.max(1, Math.round(totalSec / 60)),
  };
}

function clearTodoSession() {
  activeSession = null;
}

function finishTodoSession(completed) {
  if (!activeSession?.todoId || !activeSession.startedAt) return;

  const elapsedMs = Date.now() - activeSession.startedAt;
  const actualMinutes = Math.max(1, Math.round(elapsedMs / 60000));
  const todoId = activeSession.todoId;
  const plannedMinutes = activeSession.plannedMinutes || Math.max(1, Math.round(totalSec / 60));
  clearTodoSession();

  fetch(`/api/todos/${todoId}/pomodoro-sessions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      planned_minutes: plannedMinutes,
      actual_minutes: actualMinutes,
      completed: Boolean(completed),
    }),
  }).catch((e) => console.warn("[HOMARA] Pomodoro session save failed", e));
}

function save() {
  const state = { totalSec, remainingSec, running, mode, endAt, activeSession };
  localStorage.setItem(KEY, JSON.stringify(state));
}

function load() {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return;
    const s = JSON.parse(raw);

    totalSec = Number(s.totalSec || totalSec);
    remainingSec = Number(s.remainingSec || remainingSec);
    running = Boolean(s.running);
    mode = s.mode || mode;
    endAt = s.endAt || null;
    activeSession = s.activeSession || null;

    if (running && endAt) {
      const delta = Math.round((endAt - Date.now()) / 1000);
      remainingSec = delta;
      if (remainingSec <= 0) {
        remainingSec = 0;
        running = false;
        endAt = null;
        finishTodoSession(true);
      }
    }
  } catch (_) {}
}

function stopTick() {
  if (tickTimer) clearInterval(tickTimer);
  tickTimer = null;
}

function notifyDone() {
  const old = document.title;
  document.title = "🍅 Fertig!";
  setTimeout(() => (document.title = old), 2500);
}

function startTick() {
  stopTick();
  tickTimer = setInterval(() => {
    if (!running) return;

    if (endAt) {
      remainingSec = Math.round((endAt - Date.now()) / 1000);
    } else {
      remainingSec -= 1;
    }

    if (remainingSec <= 0) {
      remainingSec = 0;
      running = false;
      endAt = null;
      stopTick();
      finishTodoSession(true);
      notifyDone();
    }

    updateUI();
    save();
  }, 250);
}

function setPreset(min) {
  if (running || activeSession) finishTodoSession(false);
  stopTick();
  running = false;
  totalSec = min * 60;
  remainingSec = totalSec;
  endAt = null;
  setModeByPreset(min);
  updateUI();
  save();
}

function toggleStart() {
  if (!running) {
    running = true;
    endAt = Date.now() + remainingSec * 1000;
    startTodoSession();
    startTick();
  } else {
    running = false;
    if (endAt) remainingSec = Math.round((endAt - Date.now()) / 1000);
    endAt = null;
    stopTick();
    finishTodoSession(false);
  }
  updateUI();
  save();
}

function reset() {
  if (running || activeSession) finishTodoSession(false);
  running = false;
  remainingSec = totalSec;
  endAt = null;
  stopTick();
  updateUI();
  save();
}

export function initPomodoro() {
  // Guard: Modul nur initialisieren, wenn die Elemente existieren
  if (!elTime() || !btnStart() || !btnReset()) return;

  // Mehrfach-Init verhindern
  if (_inited) return;
  _inited = true;

  load();
  updateFocusTask();
  updateUI();

  document.querySelectorAll("[data-preset]").forEach((b) => {
    b.addEventListener("click", () => setPreset(Number(b.dataset.preset)));
  });

  btnStart()?.addEventListener("click", toggleStart);
  btnReset()?.addEventListener("click", reset);
  document.addEventListener("homara:pomo-focus", updateFocusTask);
  window.addEventListener("storage", (e) => {
    if (e.key === FOCUS_KEY) updateFocusTask();
  });

  if (running) startTick();
}
