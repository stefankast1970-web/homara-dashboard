import { initUiCore } from "./ui_core.js";
import { initThemeAuto } from "./theme_auto.js";
import { initRewardSystem, triggerReward } from "./reward.js";

const DAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
const STATUS = [
  ["open", "Offen"],
  ["in_progress", "Aktiv"],
  ["waiting", "Wartet"],
  ["blocked", "Blockiert"],
  ["done", "Fertig"],
];

let weekStart = startOfWeek(new Date());
let todos = [];
let focus = null;
let focusTimer = null;

const $ = (sel) => document.querySelector(sel);

function safeInit(name, fn) {
  try {
    if (typeof fn === "function") fn();
  } catch (e) {
    console.error(`[HOMARA] init failed: ${name}`, e);
  }
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

function isoDate(d) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function startOfWeek(d) {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const diff = (x.getDay() + 6) % 7;
  x.setDate(x.getDate() - diff);
  return x;
}

function addDays(d, days) {
  const x = new Date(d);
  x.setDate(x.getDate() + days);
  return x;
}

function formatDate(d) {
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" });
}

function currentWeekdayIndex() {
  return (new Date().getDay() + 6) % 7;
}

function setStatus(text) {
  const el = $("#todoPageStatus");
  if (el) el.textContent = text || "";
}

function escapeHtml(s) {
  return String(s || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function fetchJson(url, opts) {
  const res = await fetch(url, { cache: "no-store", ...opts });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function statusLabel(value) {
  return STATUS.find(([key]) => key === value)?.[1] || "Offen";
}

function focusMinutesLabel(minutes) {
  const n = Number(minutes || 0);
  if (n < 60) return `${n} min`;
  const h = Math.floor(n / 60);
  const m = n % 60;
  return m ? `${h}h ${m}m` : `${h}h`;
}

function renderTitle() {
  const end = addDays(weekStart, 6);
  const el = $("#todoWeekTitle");
  if (el) el.textContent = `KW ${getWeekNumber(weekStart)} · ${formatDate(weekStart)} - ${formatDate(end)}`;
}

function getWeekNumber(d) {
  const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayNum = x.getUTCDay() || 7;
  x.setUTCDate(x.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(x.getUTCFullYear(), 0, 1));
  return Math.ceil((((x - yearStart) / 86400000) + 1) / 7);
}

function blockerOptions(todo) {
  const options = ['<option value="">Keine Blockade</option>'];
  todos
    .filter((item) => item.id !== todo.id && item.status !== "done")
    .forEach((item) => {
      const selected = Number(todo.blocked_by_todo_id) === Number(item.id) ? " selected" : "";
      options.push(`<option value="${item.id}"${selected}>${escapeHtml(item.text)}</option>`);
    });
  return options.join("");
}

function statusOptions(todo) {
  return STATUS.map(([value, label]) => {
    const selected = todo.status === value ? " selected" : "";
    return `<option value="${value}"${selected}>${label}</option>`;
  }).join("");
}

function todoCard(todo) {
  const done = todo.status === "done" || todo.done;
  const blockedText = todo.blocked_by_title
    ? `<div class="todo-blocked-note">Blockiert durch: ${escapeHtml(todo.blocked_by_title)}</div>`
    : "";
  const project = todo.project ? `<div class="todo-project">${escapeHtml(todo.project)}</div>` : "";
  const running = focus && Number(focus.todoId) === Number(todo.id);
  const focusText = running ? focusElapsedLabel() : "Fokus starten";
  const plannedTime = todo.planned_time && todo.planned_end_time
    ? `${escapeHtml(todo.planned_time)}-${escapeHtml(todo.planned_end_time)}`
    : (todo.planned_time ? escapeHtml(todo.planned_time) : "");

  return `
    <article class="todo-week-item ${done ? "is-done" : ""}" data-id="${todo.id}">
      <div class="todo-week-check">
        <input type="checkbox" data-action="done" ${done ? "checked" : ""}>
      </div>
      <div class="todo-week-time">${plannedTime}</div>
      <div class="todo-week-body">
        <div class="todo-week-main">
          <div>
            ${project}
            <div class="todo-title">${escapeHtml(todo.text)}</div>
          </div>
          <select class="todo-status-select status-${todo.status}" data-action="status">
            ${statusOptions(todo)}
          </select>
        </div>
        ${blockedText}
        <div class="todo-week-meta">
          <span>Fokuszeit: ${focusMinutesLabel(todo.focus_minutes)}</span>
          <select class="todo-block-select" data-action="blocked_by">
            ${blockerOptions(todo)}
          </select>
          <button class="btn ghost todo-focus-btn" data-action="focus">${focusText}</button>
          <button class="btn ghost todo-delete-btn" data-action="delete">Loeschen</button>
        </div>
      </div>
    </article>
  `;
}

function renderDay(dayIndex) {
  const d = addDays(weekStart, dayIndex);
  const dayTodos = todos.filter((todo) => Number(todo.day) === dayIndex);
  const items = dayTodos.length
    ? dayTodos.map(todoCard).join("")
    : '<div class="todo-empty">Keine Aufgaben</div>';

  return `
    <section class="todo-day-section">
      <header class="todo-day-header">
        <div>${DAY_NAMES[dayIndex]}</div>
        <span>${formatDate(d)}</span>
      </header>
      <div class="todo-day-items">${items}</div>
    </section>
  `;
}

function render() {
  renderTitle();
  const list = $("#todoWeekList");
  if (!list) return;
  list.innerHTML = DAY_NAMES.map((_, i) => renderDay(i)).join("");
}

async function loadWeek() {
  setStatus("Lade...");
  const data = await fetchJson(`/api/todos/week?week_start=${isoDate(weekStart)}`);
  todos = Array.isArray(data.todos)
    ? data.todos.map((todo) => ({
        ...todo,
        day: todo.day === null || todo.day === undefined ? currentWeekdayIndex() : todo.day,
      }))
    : [];
  setStatus("");
  render();
}

async function addTodo() {
  const textEl = $("#todoTextInput");
  const projectEl = $("#todoProjectInput");
  const timeEl = $("#todoTimeInput");
  const endTimeEl = $("#todoEndTimeInput");
  const dayEl = $("#todoDayInput");
  const text = textEl?.value.trim() || "";
  if (!text) return;

  await fetchJson("/api/todos/week", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      text,
      project: projectEl?.value.trim() || "",
      planned_time: timeEl?.value || "",
      planned_end_time: endTimeEl?.value || "",
      day: dayEl?.value ?? "",
      week_start: isoDate(weekStart),
    }),
  });

  textEl.value = "";
  if (timeEl) timeEl.value = "";
  if (endTimeEl) endTimeEl.value = "";
  await loadWeek();
}

async function patchTodo(id, payload) {
  await fetchJson(`/api/todos/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

function isTodoDone(todo) {
  return Boolean(todo && (todo.status === "done" || todo.done));
}

function rewardDone(todo) {
  triggerReward({
    title: "Aufgabe erledigt",
    text: todo?.text ? `${todo.text} abgeschlossen.` : "Aufgabe abgeschlossen.",
  });
}

async function deleteTodo(id) {
  await fetchJson(`/api/todos/${id}`, { method: "DELETE" });
}

function focusElapsedMinutes() {
  if (!focus) return 0;
  return Math.max(1, Math.round((Date.now() - focus.startedAt) / 60000));
}

function focusElapsedLabel() {
  if (!focus) return "Fokus starten";
  return `Stop ${focusElapsedMinutes()} min`;
}

function refreshFocusButtons() {
  if (!focus) return;
  document.querySelectorAll(`[data-id="${focus.todoId}"] [data-action="focus"]`).forEach((btn) => {
    btn.textContent = focusElapsedLabel();
  });
}

async function toggleFocus(todoId) {
  if (focus && Number(focus.todoId) === Number(todoId)) {
    const actual = focusElapsedMinutes();
    const planned = focus.plannedMinutes || 25;
    const completed = actual >= planned;
    window.clearInterval(focusTimer);
    focusTimer = null;
    focus = null;

    await fetchJson(`/api/todos/${todoId}/pomodoro-sessions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ planned_minutes: planned, actual_minutes: actual, completed }),
    });
    await loadWeek();
    return;
  }

  if (focus) {
    setStatus("Es laeuft bereits ein Fokus.");
    window.setTimeout(() => setStatus(""), 1800);
    return;
  }

  focus = { todoId, startedAt: Date.now(), plannedMinutes: 25 };
  focusTimer = window.setInterval(refreshFocusButtons, 10000);
  await patchTodo(todoId, { status: "in_progress" });
  await loadWeek();
}

function wireEvents() {
  $("#todoPrevWeek")?.addEventListener("click", async () => {
    weekStart = addDays(weekStart, -7);
    await loadWeek();
  });
  $("#todoCurrentWeek")?.addEventListener("click", async () => {
    weekStart = startOfWeek(new Date());
    await loadWeek();
  });
  $("#todoNextWeek")?.addEventListener("click", async () => {
    weekStart = addDays(weekStart, 7);
    await loadWeek();
  });
  $("#todoAddWeekBtn")?.addEventListener("click", addTodo);
  $("#todoTextInput")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addTodo();
    }
  });

  $("#todoWeekList")?.addEventListener("change", async (e) => {
    const item = e.target.closest("[data-id]");
    if (!item) return;
    const id = Number(item.dataset.id);
    const action = e.target.dataset.action;
    const todo = todos.find((entry) => Number(entry.id) === id);
    const wasDone = isTodoDone(todo);

    if (action === "done") {
      await patchTodo(id, { done: e.target.checked });
      if (e.target.checked && !wasDone) rewardDone(todo);
      await loadWeek();
    }
    if (action === "status") {
      await patchTodo(id, { status: e.target.value });
      if (e.target.value === "done" && !wasDone) rewardDone(todo);
      await loadWeek();
    }
    if (action === "blocked_by") {
      const blockedBy = e.target.value || null;
      await patchTodo(id, {
        blocked_by_todo_id: blockedBy,
        status: blockedBy ? "blocked" : "open",
      });
      await loadWeek();
    }
  });

  $("#todoWeekList")?.addEventListener("click", async (e) => {
    const button = e.target.closest("button[data-action]");
    if (!button) return;
    const item = button.closest("[data-id]");
    if (!item) return;
    const id = Number(item.dataset.id);

    if (button.dataset.action === "delete") {
      await deleteTodo(id);
      await loadWeek();
    }
    if (button.dataset.action === "focus") {
      await toggleFocus(id);
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  safeInit("ui_core", initUiCore);
  safeInit("theme_auto", initThemeAuto);
  safeInit("reward", initRewardSystem);
  wireEvents();
  const daySelect = $("#todoDayInput");
  if (daySelect) daySelect.value = String(currentWeekdayIndex());
  await loadWeek();
});
