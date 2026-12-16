let _inited = false;
let todos = [];

const elList = () => document.getElementById("todoList");
const elInput = () => document.getElementById("todoInput");
const elAddBtn = () => document.getElementById("todoAddBtn");

function escapeHtml(s) {
  return String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function render() {
  const list = elList();
  if (!list) return;

  list.innerHTML = "";

  todos.forEach((t, i) => {
    const item = document.createElement("div");
    item.className = "todo-item" + (t.done ? " done" : "");

    // Wichtig: Text escapen (sonst kann HTML eingeschleust werden)
    item.innerHTML = `
      <div class="todo-left">
        <input type="checkbox" ${t.done ? "checked" : ""} data-index="${i}">
        <span>${escapeHtml(t.text)}</span>
      </div>
      <button type="button" data-delete="${i}">✕</button>
    `;

    list.appendChild(item);
  });
}

async function load() {
  try {
    const r = await fetch("/api/todos", { headers: { "Accept": "application/json" } });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const data = await r.json();
    todos = Array.isArray(data) ? data : [];
  } catch (e) {
    console.warn("Todo load failed:", e);
    todos = [];
  }
  render();
}

async function save() {
  try {
    const r = await fetch("/api/todos", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(todos),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
  } catch (e) {
    console.warn("Todo save failed:", e);
    // UI trotzdem aktualisieren, damit es sich nicht "kaputt" anfühlt
  }
  render();
}

function addTodoFromInput() {
  const input = elInput();
  if (!input) return;

  const text = input.value.trim();
  if (!text) return;

  todos.push({ text, done: false });
  input.value = "";
  save();
}

export function initTodo() {
  // Guard: wenn das Widget nicht existiert, nichts tun
  if (!elList() || !elInput() || !elAddBtn()) return;

  if (_inited) return;
  _inited = true;

  // Add Button
  elAddBtn()?.addEventListener("click", addTodoFromInput);

  // Enter im Input
  elInput()?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      addTodoFromInput();
    }
  });

  // Event Delegation: ein Listener für Checkbox + Delete
  elList()?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-delete]");
    if (!btn) return;

    const i = Number(btn.dataset.delete);
    if (Number.isNaN(i)) return;

    todos.splice(i, 1);
    save();
  });

  elList()?.addEventListener("change", (e) => {
    const cb = e.target.closest('input[type="checkbox"][data-index]');
    if (!cb) return;

    const i = Number(cb.dataset.index);
    if (Number.isNaN(i) || !todos[i]) return;

    todos[i].done = cb.checked;
    save();
  });

  load();
}