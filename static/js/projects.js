const $ = (selector, root = document) => root.querySelector(selector);
const PROJECT_CATEGORIES = ["Arbeit", "Eigene Projekte", "Kreativ & Lernen", "Alltag"];
let projectData = null;

function escapeHtml(value) {
  return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, { headers: { "Content-Type": "application/json", ...(options.headers || {}) }, ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function statusOptions(project) {
  return [["active", "Aktiv"], ["waiting", "Wartet"], ["paused", "Pausiert"], ["done", "Abgeschlossen"]]
    .map(([value, label]) => `<option value="${value}"${project.manual_status === value ? " selected" : ""}>${label}</option>`).join("");
}

function priorityOptions(project) {
  return [[1, "Kann warten"], [2, "Wenn Zeit ist"], [3, "Normal"], [4, "Wichtig"], [5, "Hat Vorrang"]]
    .map(([value, label]) => `<option value="${value}"${Number(project.priority) === value ? " selected" : ""}>${label}</option>`).join("");
}

function categoryOptions(selected) {
  return PROJECT_CATEGORIES.map((value) => `<option value="${escapeHtml(value)}"${selected === value ? " selected" : ""}>${escapeHtml(value)}</option>`).join("");
}

function recurrenceOptions(todo) {
  return [["none", "Kein Turnus"], ["daily", "Täglich"], ["weekly", "Wöchentlich"], ["biweekly", "Alle 2 Wochen"], ["monthly", "Monatlich"], ["quarterly", "Vierteljährlich"], ["yearly", "Jährlich"]]
    .map(([value, label]) => `<option value="${value}"${(todo.recurrence || "none") === value ? " selected" : ""}>${label}</option>`).join("");
}

function projectTodo(todo) {
  const scheduled = Boolean(todo.scheduled_date);
  const blocked = todo.status === "blocked" || todo.blocked_by_title;
  return `<div class="project-todo ${blocked ? "is-blocked" : ""}" data-todo-id="${todo.id}">
    <input type="checkbox" data-action="done" aria-label="Aufgabe erledigen">
    <input class="project-todo-text" data-action="text" value="${escapeHtml(todo.text)}" maxlength="500" aria-label="Aufgabe bearbeiten">
    <span class="project-todo-kind">${scheduled ? "Terminiert" : "Vorrat"}</span>
    <input class="project-todo-date" type="date" data-action="schedule" value="${escapeHtml(todo.scheduled_date || "")}" aria-label="Aufgabe terminieren">
    <select class="project-todo-recurrence" data-action="recurrence" aria-label="Turnus festlegen">${recurrenceOptions(todo)}</select>
  </div>`;
}

function projectTodos(project) {
  const items = Array.isArray(project.todos) && project.todos.length
    ? project.todos.map(projectTodo).join("")
    : '<div class="project-todos-empty">Noch keine offene Aufgabe.</div>';
  return `<details class="project-todos">
    <summary>Projektaufgaben <span>${project.open_tasks}</span></summary>
    <div class="project-todos-list">${items}</div>
    <div class="project-todo-add">
      <input type="text" maxlength="500" data-action="new-todo" placeholder="Neue Aufgabe – zunächst ohne Termin">
      <button class="btn ghost" type="button" data-action="add-todo">Hinzufügen</button>
    </div>
    <a class="project-plan-link" href="/todos?project=${encodeURIComponent(project.name)}">Wochenplanung öffnen</a>
  </details>`;
}

function projectCard(project) {
  const nextTask = project.next_task
    ? `<div class="project-next"><div class="project-next-head"><span>Nächster Schritt</span><span>${escapeHtml(project.next_task.when_label || "")}</span></div><strong>${escapeHtml(project.next_task.text)}</strong></div>`
    : '<div class="project-next"><div class="project-next-head"><span>Nächster Schritt</span></div><strong>Noch keine offene Aufgabe</strong></div>';
  return `<article class="project-card" data-id="${project.id}" data-status="${escapeHtml(project.status)}">
    <div class="project-card-head"><input class="project-title" data-field="name" maxlength="120" value="${escapeHtml(project.name)}" aria-label="Projektname bearbeiten"><span class="project-status">${escapeHtml(project.status_label)}</span></div>
    <div class="project-meta"><span>${project.open_tasks} offen</span><span>${project.blocked_tasks} blockiert</span><span>${project.focus_minutes} Fokus-Min.</span></div>
    ${nextTask}
    ${projectTodos(project)}
    <div class="project-settings">
      <select class="project-control project-category" data-field="category">${categoryOptions(project.category)}</select>
      <select class="project-control" data-field="status">${statusOptions(project)}</select>
      <select class="project-control" data-field="priority">${priorityOptions(project)}</select>
      <textarea class="project-note" data-field="summary" placeholder="Worum geht es gerade?">${escapeHtml(project.summary || "")}</textarea>
      <button class="btn primary project-save" type="button">Speichern</button>
    </div></article>`;
}

function renderWidget(items) {
  const root = $("#projectWidgetPreview");
  root.innerHTML = items.length ? items.map((item) => `<div class="widget-preview-item">
    <span class="widget-preview-label">${escapeHtml(item.label)}</span><strong>${escapeHtml(item.project)}</strong><span>${escapeHtml(item.text)}</span>
  </div>`).join("") : '<div class="widget-preview-item"><strong>Alles ruhig</strong><span>Noch keine offenen Projektschritte.</span></div>';
}

function render(data) {
  projectData = data;
  const category = $("#projectCategoryFilter")?.value || "all";
  const visibleProjects = category === "all" ? data.projects : data.projects.filter((project) => project.category === category);
  $("#projectCount").textContent = data.summary.project_count;
  $("#openTaskCount").textContent = data.summary.open_tasks;
  $("#blockedProjectCount").textContent = data.summary.blocked_projects;
  renderWidget(data.widget || []);
  $("#projectsGrid").innerHTML = visibleProjects.length ? visibleProjects.map(projectCard).join("")
    : '<div class="projects-empty">Lege dein erstes Projekt an. Aufgaben mit Projektnamen werden automatisch zugeordnet.</div>';
}

async function loadProjects() { render(await fetchJson("/api/projects")); }

async function createProject() {
  const name = $("#newProjectName").value.trim();
  if (!name) return;
  await fetchJson("/api/projects", { method: "POST", body: JSON.stringify({ name, summary: $("#newProjectSummary").value.trim(), category: $("#newProjectCategory").value }) });
  $("#newProjectName").value = "";
  $("#newProjectSummary").value = "";
  await loadProjects();
}

async function saveProject(card) {
  const payload = {};
  card.querySelectorAll("[data-field]").forEach((input) => { payload[input.dataset.field] = input.dataset.field === "priority" ? Number(input.value) : input.value; });
  await fetchJson(`/api/projects/${Number(card.dataset.id)}`, { method: "PATCH", body: JSON.stringify(payload) });
  await loadProjects();
}

async function addProjectTodo(card) {
  const input = card.querySelector('[data-action="new-todo"]');
  const text = input?.value.trim() || "";
  if (!text) return;
  await fetchJson(`/api/projects/${Number(card.dataset.id)}/todos`, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
  await loadProjects();
}

async function patchTodo(todoId, payload) {
  await fetchJson(`/api/todos/${todoId}`, { method: "PATCH", body: JSON.stringify(payload) });
  await loadProjects();
}

$("#createProject")?.addEventListener("click", () => createProject().catch((error) => alert(error.message)));
$("#newProjectName")?.addEventListener("keydown", (event) => { if (event.key === "Enter") createProject().catch((error) => alert(error.message)); });
$("#projectCategoryFilter")?.addEventListener("change", () => { if (projectData) render(projectData); });
$("#projectsGrid")?.addEventListener("click", (event) => {
  const saveButton = event.target.closest(".project-save");
  if (saveButton) saveProject(saveButton.closest(".project-card")).catch((error) => alert(error.message));
  const addButton = event.target.closest('[data-action="add-todo"]');
  if (addButton) addProjectTodo(addButton.closest(".project-card")).catch((error) => alert(error.message));
});
$("#projectsGrid")?.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && event.target.matches('[data-action="new-todo"]')) {
    event.preventDefault();
    addProjectTodo(event.target.closest(".project-card")).catch((error) => alert(error.message));
  }
});
$("#projectsGrid")?.addEventListener("change", (event) => {
  const row = event.target.closest("[data-todo-id]");
  if (!row) return;
  const todoId = Number(row.dataset.todoId);
  if (event.target.dataset.action === "done") patchTodo(todoId, { done: event.target.checked }).catch((error) => alert(error.message));
  if (event.target.dataset.action === "text") patchTodo(todoId, { text: event.target.value }).catch((error) => alert(error.message));
  if (event.target.dataset.action === "schedule") patchTodo(todoId, { scheduled_date: event.target.value }).catch((error) => alert(error.message));
  if (event.target.dataset.action === "recurrence") patchTodo(todoId, { recurrence: event.target.value }).catch((error) => alert(error.message));
});
loadProjects().catch((error) => { $("#projectsGrid").innerHTML = `<div class="projects-empty">${escapeHtml(error.message)}</div>`; });
