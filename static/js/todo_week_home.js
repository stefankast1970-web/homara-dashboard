import { triggerReward } from "./reward.js";

const DAY_SHORT = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"];
const STATUS = [
  ["open", "Offen"],
  ["in_progress", "Aktiv"],
  ["waiting", "Wartet"],
  ["blocked", "Blockiert"],
  ["done", "Fertig"],
];

let weekStart = startOfWeek(new Date());
let todos = [];
const POMO_FOCUS_KEY = "homara_pomo_focus_todo";

const $ = (sel) => document.querySelector(sel);

function pad2(n) {
  return String(n).padStart(2, "0");
}

function isoDate(d) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function startOfWeek(d) {
  const x = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  x.setDate(x.getDate() - ((x.getDay() + 6) % 7));
  return x;
}

function addDays(d, days) {
  const x = new Date(d);
  x.setDate(x.getDate() + days);
  return x;
}

function currentWeekdayIndex() {
  return (new Date().getDay() + 6) % 7;
}

function formatDate(d) {
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" });
}

function getWeekNumber(d) {
  const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayNum = x.getUTCDay() || 7;
  x.setUTCDate(x.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(x.getUTCFullYear(), 0, 1));
  return Math.ceil((((x - yearStart) / 86400000) + 1) / 7);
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

function statusOptions(todo) {
  return STATUS.map(([value, label]) => {
    const selected = todo.status === value ? " selected" : "";
    return `<option value="${value}"${selected}>${label}</option>`;
  }).join("");
}

function focusMinutesLabel(minutes) {
  const n = Number(minutes || 0);
  if (n <= 0) return "";
  if (n < 60) return `${n} min`;
  const h = Math.floor(n / 60);
  const m = n % 60;
  return m ? `${h}h ${m}m` : `${h}h`;
}

function openTodoModal() {
  const modal = $("#homeTodoModal");
  if (!modal) return;
  modal.classList.remove("hidden");
  modal.setAttribute("aria-hidden", "false");
  const daySelect = $("#homeTodoDay");
  if (daySelect) daySelect.value = String(currentWeekdayIndex());
  window.setTimeout(() => $("#homeTodoText")?.focus(), 0);
}

function closeTodoModal() {
  const modal = $("#homeTodoModal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.setAttribute("aria-hidden", "true");
}

function renderTodo(todo) {
  const done = todo.status === "done" || todo.done;
  const project = todo.project ? `<div class="todo-paper-project">${escapeHtml(todo.project)}</div>` : "";
  const plannedTime = todo.planned_time && todo.planned_end_time
    ? `${escapeHtml(todo.planned_time)}-${escapeHtml(todo.planned_end_time)}`
    : (todo.planned_time ? escapeHtml(todo.planned_time) : "");
  const focusTime = focusMinutesLabel(todo.focus_minutes);
  const focusMeta = focusTime ? `<div class="todo-paper-focus">Fokus: ${escapeHtml(focusTime)}</div>` : "";

  return `
    <div class="todo-paper-item ${done ? "is-done" : ""}" data-id="${todo.id}">
      <input type="checkbox" data-action="done" ${done ? "checked" : ""}>
      <div class="todo-paper-time">${plannedTime}</div>
      <div class="todo-paper-text">
        ${project}
        <div class="todo-paper-task">${escapeHtml(todo.text)}</div>
        ${focusMeta}
      </div>
      <select class="todo-paper-status status-${todo.status}" data-action="status">
        ${statusOptions(todo)}
      </select>
      <button class="todo-paper-pomo" type="button" data-action="pomo-focus" title="Pomodoro-Fokus setzen">🍅</button>
    </div>
  `;
}

function setPomodoroFocus(todo) {
  localStorage.setItem(POMO_FOCUS_KEY, JSON.stringify({
    id: todo.id,
    text: todo.text || "",
    project: todo.project || "",
  }));

  document.dispatchEvent(new CustomEvent("homara:pomo-focus"));
  document.dispatchEvent(new CustomEvent("homara:activate-tab", {
    detail: { tabId: "tab-pomo" },
  }));
}

function renderDay(dayIndex) {
  const items = todos.filter((todo) => Number(todo.day) === dayIndex);
  const rows = items.map(renderTodo);
  while (rows.length < 3) rows.push('<div class="todo-paper-line"></div>');

  return `
    <section class="todo-paper-day">
      <div class="todo-paper-day-title">${DAY_SHORT[dayIndex]}</div>
      <div class="todo-paper-day-lines">${rows.join("")}</div>
    </section>
  `;
}

function render() {
  const title = $("#homeTodoWeekTitle");
  const list = $("#homeTodoWeek");
  const currentBtn = $("#homeTodoCurrentWeek");
  if (!title || !list) return;

  title.textContent = `${formatDate(weekStart)} - ${formatDate(addDays(weekStart, 6))}`;
  if (currentBtn) currentBtn.textContent = `KW ${getWeekNumber(weekStart)}`;
  list.innerHTML = DAY_SHORT.map((_, i) => renderDay(i)).join("");
}

async function loadWeek() {
  const data = await fetchJson(`/api/todos/week?week_start=${isoDate(weekStart)}`);
  todos = Array.isArray(data.todos)
    ? data.todos.map((todo) => ({
        ...todo,
        day: todo.day === null || todo.day === undefined ? currentWeekdayIndex() : todo.day,
      }))
    : [];
  render();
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

async function addTodo() {
  const text = $("#homeTodoText")?.value.trim() || "";
  if (!text) return;

  await fetchJson("/api/todos/week", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      text,
      project: $("#homeTodoProject")?.value.trim() || "",
      planned_time: $("#homeTodoTime")?.value || "",
      planned_end_time: $("#homeTodoEndTime")?.value || "",
      day: $("#homeTodoDay")?.value ?? "",
      week_start: isoDate(weekStart),
    }),
  });

  $("#homeTodoText").value = "";
  if ($("#homeTodoTime")) $("#homeTodoTime").value = "";
  if ($("#homeTodoEndTime")) $("#homeTodoEndTime").value = "";
  closeTodoModal();
  await loadWeek();
}

function wireEvents() {
  $("#homeTodoPrevWeek")?.addEventListener("click", async () => {
    weekStart = addDays(weekStart, -7);
    await loadWeek();
  });
  $("#homeTodoCurrentWeek")?.addEventListener("click", async () => {
    weekStart = startOfWeek(new Date());
    await loadWeek();
  });
  $("#homeTodoNextWeek")?.addEventListener("click", async () => {
    weekStart = addDays(weekStart, 7);
    await loadWeek();
  });
  $("#homeTodoOpenModal")?.addEventListener("click", openTodoModal);
  $("#homeTodoCloseModal")?.addEventListener("click", closeTodoModal);
  $("#homeTodoAdd")?.addEventListener("click", addTodo);
  $("#homeTodoText")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addTodo();
    }
  });
  $("#homeTodoModal")?.addEventListener("click", (e) => {
    if (e.target?.dataset?.action === "close-modal") closeTodoModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeTodoModal();
  });

  $("#homeTodoWeek")?.addEventListener("change", async (e) => {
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
  });

  $("#homeTodoWeek")?.addEventListener("click", (e) => {
    const button = e.target.closest("[data-action='pomo-focus']");
    if (!button) return;

    const item = button.closest("[data-id]");
    const todo = todos.find((entry) => Number(entry.id) === Number(item?.dataset.id));
    if (todo) setPomodoroFocus(todo);
  });

  window.addEventListener("homara:todos-changed", () => {
    loadWeek().catch((e) => console.warn("Home todo refresh failed:", e));
  });
}

export function initHomeWeekTodos() {
  if (!$("#homeTodoWeek")) return;
  const daySelect = $("#homeTodoDay");
  if (daySelect) daySelect.value = String(currentWeekdayIndex());
  wireEvents();
  loadWeek().catch((e) => console.warn("Home todo week failed:", e));
}
