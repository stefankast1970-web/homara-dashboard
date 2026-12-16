import { initPomodoro } from "./pomodoro.js";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

const state = { today: [], projects: [], shopping: [], calendar: [], householdAccounts: [], householdEntries: [], householdRecurring: [], notebooks: [], notePages: [], noteSubcategories: [], selectedNotebookId: null, selectedNoteSubcategory: "", selectedNote: null, noteTrash: false, selectedTodo: null, planning: null, weather: null, view: "today" };
const PRIORITY_LABELS = { 1: "Kann warten", 2: "Wenn Zeit ist", 3: "Normal", 4: "Wichtig", 5: "Hat Vorrang" };
const SHOPPING_RUBRIC_LABELS = {
  lebensmittel: "Lebensmittel",
  haushalt: "Haushalt",
  hobby: "Hobby",
  kleidung: "Kleidung",
  gesundheit: "Gesundheit",
  technik: "Technik",
  geschenke: "Geschenke",
  sonstiges: "Sonstiges",
};
const SHOPPING_RUBRIC_ORDER = Object.keys(SHOPPING_RUBRIC_LABELS);
const HOUSEHOLD_CATEGORY_LABELS = {
  salary: "Gehalt", housing: "Wohnen", groceries: "Lebensmittel", mobility: "Mobilität",
  leisure: "Freizeit", health: "Gesundheit", household: "Haushalt", contracts: "Verträge", other: "Sonstige",
};
const HOUSEHOLD_ACCOUNT_TYPE_LABELS = { checking: "Girokonto", cash: "Bargeld", savings: "Sparkonto", credit: "Kreditkarte", other: "Sonstiges" };
const euroFormatter = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
let mobileShoppingStoreFilter = localStorage.getItem("homara-mobile-shopping-store-filter") || "__all__";
let noteSaveTimer = null;

function escapeHtml(value) {
  return String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;").replaceAll('"', "&quot;").replaceAll("'", "&#039;");
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, {
    cache: "no-store",
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function isoDate(date) {
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function startOfWeek(date) {
  const result = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  result.setDate(result.getDate() - ((result.getDay() + 6) % 7));
  return result;
}

function todayIndex() { return (new Date().getDay() + 6) % 7; }
function isDone(item) { return item?.status === "done" || Boolean(item?.done); }

function todoScheduledDate(todo) {
  if (todo?.scheduled_date) return String(todo.scheduled_date);
  if (!todo?.week_start || todo?.day === null || todo?.day === undefined) return "";
  const date = new Date(`${todo.week_start}T12:00:00`);
  date.setDate(date.getDate() + Number(todo.day));
  return isoDate(date);
}

function todoScheduleLabel(todo) {
  const date = todoScheduledDate(todo);
  if (!date) return "Ohne Termin";
  const dateLabel = new Date(`${date}T12:00:00`).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit" });
  return [dateLabel, todo.planned_time].filter(Boolean).join(" · ");
}

let toastTimer = null;
function toast(message) {
  const element = $("#toast");
  element.textContent = message;
  element.classList.add("is-visible");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => element.classList.remove("is-visible"), 2200);
}

function setConnection(online, label = online ? "Verbunden" : "Nicht erreichbar") {
  const element = $("#connectionState");
  element.classList.toggle("is-online", online);
  element.classList.toggle("is-offline", !online);
  $("strong", element).textContent = label;
}

function taskCard(todo) {
  const time = todo.planned_time ? `${escapeHtml(todo.planned_time)}${todo.planned_end_time ? `–${escapeHtml(todo.planned_end_time)}` : ""}` : "Heute";
  return `<article class="task-card${isDone(todo) ? " is-done" : ""}" data-todo-id="${todo.id}">
    <input class="todo-done" type="checkbox" ${isDone(todo) ? "checked" : ""} aria-label="Aufgabe erledigt">
    <span><small>${escapeHtml(todo.project || time)}</small><strong>${escapeHtml(todo.text)}</strong></span>
    <button class="todo-plan-button" data-action="plan-todo" type="button">${escapeHtml(todoScheduleLabel(todo))}</button>
  </article>`;
}

async function loadToday() {
  const weekStart = startOfWeek(new Date());
  const [data, planningData] = await Promise.all([
    fetchJson(`/api/todos/week?week_start=${isoDate(weekStart)}`),
    fetchJson("/api/planning"),
  ]);
  state.today = (data.todos || []).filter((todo) => Number(todo.day) === todayIndex());
  state.planning = planningData.planning || {};
  const open = state.today.filter((todo) => !isDone(todo));
  $("#todaySummary").textContent = open.length ? `${open.length} ${open.length === 1 ? "Aufgabe" : "Aufgaben"}` : "Nichts geplant";
  $("#todayTasks").innerHTML = state.today.length ? state.today.map(taskCard).join("") : '<div class="empty-state">Dein Tag ist frei. Plane nur ein, was heute wirklich dran ist.</div>';
  renderPlanning();
  fetchJson("/api/weather").then((weather) => {
    state.weather = weather || {};
    renderWeather();
  }).catch(() => {
    state.weather = { error: true };
    renderWeather();
  });
}

function renderPlanning() {
  const action = state.planning?.next_action || {};
  const task = action.task || {};
  $("#nextActionTitle").textContent = action.title || "Heute ist nichts geplant";
  $("#nextActionReason").textContent = action.reason || "Im Projektvorrat kannst du bewusst den nächsten Schritt auswählen.";
  const meta = [task.project, task.day_label, task.planned_time].filter(Boolean);
  $("#nextActionMeta").innerHTML = meta.map((value) => `<span>${escapeHtml(value)}</span>`).join("");
  $("#nextActionStart").hidden = action.kind === "none";
  $("#nextActionDone").hidden = action.kind !== "task" || !task.id;
}

function weatherSymbol(weather) {
  const description = String(weather?.desc || "").toLowerCase();
  if (description.includes("regen") || description.includes("niesel")) return "☂";
  if (description.includes("schnee")) return "❄";
  if (description.includes("gewitter")) return "ϟ";
  if (description.includes("klar")) return "☀";
  if (description.includes("wol") || description.includes("bedeckt")) return "☁";
  return "◌";
}

function renderWeather() {
  const weather = state.weather || {};
  if (weather.error) {
    $("#weatherNow").textContent = "Gerade nicht verfügbar";
    $("#weatherDetail").textContent = "";
    return;
  }
  $("#weatherSymbol").textContent = weatherSymbol(weather);
  $("#weatherPlace").textContent = String(weather.place || "Wetter").toUpperCase();
  $("#weatherNow").textContent = Number.isFinite(Number(weather.temp)) ? `${Math.round(Number(weather.temp))}° · ${weather.desc || ""}` : (weather.desc || "Wetter");
  const details = [];
  if (weather.feels_like !== null && weather.feels_like !== undefined) details.push(`gefühlt ${Math.round(Number(weather.feels_like))}°`);
  if (weather.humidity !== null && weather.humidity !== undefined) details.push(`${weather.humidity}% Luft`);
  $("#weatherDetail").textContent = details.join(" · ");
}

function projectCard(project) {
  const next = project.next_task?.text || "Noch kein nächster Schritt";
  const todos = (project.todos || []).map((todo) => `<article class="project-task" data-todo-id="${todo.id}">
    <input class="todo-done" type="checkbox" aria-label="Aufgabe erledigt">
    <span class="project-task-copy"><strong>${escapeHtml(todo.text)}</strong><small>${escapeHtml(todoScheduleLabel(todo))}</small></span>
    <button class="todo-plan-button" data-action="plan-todo" type="button">Planen</button>
  </article>`).join("") || '<div class="empty-state">Noch keine offene Aufgabe.</div>';
  return `<details class="project-card" data-project-id="${project.id}">
    <summary>
      <div class="project-title-row"><strong>${escapeHtml(project.name)}</strong><span class="priority">${escapeHtml(PRIORITY_LABELS[project.priority] || "Normal")}</span></div>
      <div class="project-next">Nächster Schritt · <b>${escapeHtml(next)}</b></div>
    </summary>
    <div class="project-body">${todos}
      <form class="project-add"><input maxlength="500" placeholder="Neue Aufgabe"><button type="submit">Hinzufügen</button></form>
    </div>
  </details>`;
}

async function loadProjects() {
  const data = await fetchJson("/api/projects");
  state.projects = data.projects || [];
  let category = "";
  $("#projectList").innerHTML = state.projects.map((project) => {
    const heading = project.category !== category ? `<div class="category-heading">${escapeHtml(project.category)}</div>` : "";
    category = project.category;
    return heading + projectCard(project);
  }).join("") || '<div class="empty-state">Noch keine Projekte.</div>';
}

function shoppingCard(item) {
  const quantity = [item.quantity, item.unit].filter(Boolean).join(" ");
  const detail = [
    quantity,
    item.store ? `bei ${item.store}` : "",
    Number(item.planned_cost_cents || 0) > 0 ? euroFormatter.format(Number(item.planned_cost_cents) / 100) : "",
  ].filter(Boolean).join(" · ");
  return `<label class="shopping-card${item.done ? " is-done" : ""}" data-shopping-id="${item.id}">
    <input type="checkbox" ${item.done ? "checked" : ""}>
    <span><strong>${escapeHtml(item.text)}</strong>${detail ? `<small>${escapeHtml(detail)}</small>` : ""}</span>
  </label>`;
}

function normalizedShoppingStore(value) {
  return String(value || "").trim().toLocaleLowerCase("de-DE");
}

function mobileItemMatchesStore(item) {
  if (mobileShoppingStoreFilter === "__all__") return true;
  if (mobileShoppingStoreFilter === "__unassigned__") return !String(item.store || "").trim();
  return normalizedShoppingStore(item.store) === normalizedShoppingStore(mobileShoppingStoreFilter);
}

async function loadShopping() {
  const data = await fetchJson("/api/shopping-items");
  state.shopping = data.items || [];
  const storeMap = new Map();
  state.shopping.forEach((item) => {
    const store = String(item.store || "").trim();
    if (store && !storeMap.has(normalizedShoppingStore(store))) storeMap.set(normalizedShoppingStore(store), store);
  });
  const availableStores = [...storeMap.values()].sort((a, b) => a.localeCompare(b, "de"));
  if (!["__all__", "__unassigned__", ...availableStores].some((value) => normalizedShoppingStore(value) === normalizedShoppingStore(mobileShoppingStoreFilter))) {
    mobileShoppingStoreFilter = "__all__";
  }
  const filter = $("#mobileShoppingStoreFilter");
  filter.innerHTML = `<option value="__all__">Alle Orte</option><option value="__unassigned__">Noch nicht festgelegt</option>${availableStores.map((store) => `<option value="${escapeHtml(store)}">${escapeHtml(store)}</option>`).join("")}`;
  filter.value = mobileShoppingStoreFilter;

  const activeItems = state.shopping.filter((item) => !item.done && mobileItemMatchesStore(item));
  const doneItems = state.shopping.filter((item) => item.done && mobileItemMatchesStore(item));
  const stores = ["Rewe", "Edeka", "Aldi", "Lidl", "Amazon", "IKEA", ...state.shopping.map((item) => item.store).filter(Boolean)];
  $("#mobileShoppingStoreOptions").innerHTML = [...new Set(stores)].sort((a, b) => a.localeCompare(b, "de"))
    .map((store) => `<option value="${escapeHtml(store)}"></option>`).join("");
  const total = activeItems.reduce((sum, item) => sum + Number(item.planned_cost_cents || 0), 0);
  $("#mobileShoppingTotal").textContent = euroFormatter.format(total / 100);
  $("#nutritionHint").textContent = data.nutrition_hint?.text || data.nutrition_hint || "";

  const groups = SHOPPING_RUBRIC_ORDER.map((rubric) => ({
    rubric,
    items: activeItems.filter((item) => (item.rubric || "sonstiges") === rubric),
  })).filter((group) => group.items.length);

  const activeHtml = groups.map((group) => {
    const subtotal = group.items.reduce((sum, item) => sum + Number(item.planned_cost_cents || 0), 0);
    return `<section class="mobile-shopping-rubric">
      <header><strong>${SHOPPING_RUBRIC_LABELS[group.rubric]}</strong><span>${euroFormatter.format(subtotal / 100)}</span></header>
      <div class="stack">${group.items.map(shoppingCard).join("")}</div>
    </section>`;
  }).join("");
  const doneHtml = doneItems.length
    ? `<details class="mobile-shopping-done"><summary>Erledigt · ${doneItems.length}</summary><div class="stack">${doneItems.map(shoppingCard).join("")}</div></details>`
    : "";
  $("#shoppingList").innerHTML = activeHtml || '<div class="empty-state">Die Einkaufsliste ist leer.</div>';
  $("#shoppingList").insertAdjacentHTML("beforeend", doneHtml);
}

function householdDateLabel(value) {
  return new Date(`${value}T12:00:00`).toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit" });
}

function householdEntryCard(entry) {
  const amount = euroFormatter.format(Number(entry.amount_cents || 0) / 100);
  const sign = entry.type === "income" ? "+" : "−";
  return `<article class="household-entry-card ${entry.type}">
    <time>${escapeHtml(householdDateLabel(entry.booked_on))}</time>
    <span><strong>${escapeHtml(entry.description)}</strong><small>${escapeHtml(entry.account_name)} · ${escapeHtml(HOUSEHOLD_CATEGORY_LABELS[entry.category] || "Sonstige")}</small></span>
    <b>${sign}${escapeHtml(amount)}</b>
  </article>`;
}

function householdRecurringCard(entry) {
  const rhythm = entry.frequency === "every_n_days"
    ? `alle ${entry.interval_days} Tage`
    : `monatlich am ${entry.day_of_month}.`;
  return `<article class="household-recurring-card">
    <span><strong>${escapeHtml(entry.description)}</strong><small>${escapeHtml(entry.account_name)} · ${escapeHtml(rhythm)} · ab ${escapeHtml(householdDateLabel(entry.starts_on))}</small></span>
    <b>${escapeHtml(euroFormatter.format(Number(entry.amount_cents || 0) / 100))}</b>
  </article>`;
}

async function loadHousehold() {
  const month = $("#mobileHouseholdMonth").value || isoDate(new Date()).slice(0, 7);
  const accountId = $("#mobileHouseholdAccountFilter").value;
  const query = new URLSearchParams({ month });
  if (accountId) query.set("account_id", accountId);
  const [accountsData, entriesData, recurringData] = await Promise.all([
    fetchJson("/api/household-accounts"),
    fetchJson(`/api/household-entries?${query}`),
    fetchJson("/api/household-recurring-entries"),
  ]);
  state.householdAccounts = accountsData.accounts || [];
  state.householdEntries = entriesData.entries || [];
  state.householdRecurring = recurringData.entries || [];

  const accountOptions = state.householdAccounts.filter((account) => account.active)
    .map((account) => `<option value="${account.id}">${escapeHtml(account.name)}</option>`).join("");
  const filter = $("#mobileHouseholdAccountFilter");
  const previousFilter = accountId;
  filter.innerHTML = `<option value="">Alle Konten</option>${accountOptions}`;
  filter.value = previousFilter;
  const bookingAccount = $("#mobileHouseholdAccount");
  const previousBookingAccount = bookingAccount.value;
  bookingAccount.innerHTML = accountOptions;
  if (previousBookingAccount && state.householdAccounts.some((account) => String(account.id) === previousBookingAccount)) bookingAccount.value = previousBookingAccount;

  const summary = entriesData.summary || {};
  $("#mobileHouseholdIncome").textContent = euroFormatter.format(Number(summary.income_cents || 0) / 100);
  $("#mobileHouseholdExpense").textContent = euroFormatter.format(Number(summary.expense_cents || 0) / 100);
  $("#mobileHouseholdBalance").textContent = euroFormatter.format(Number(summary.balance_cents || 0) / 100);
  $("#mobileHouseholdBalance").classList.toggle("is-negative", Number(summary.balance_cents || 0) < 0);

  $("#mobileHouseholdAccounts").innerHTML = state.householdAccounts.map((account) => `<article class="household-account-card">
    <span>${escapeHtml(HOUSEHOLD_ACCOUNT_TYPE_LABELS[account.type] || "Konto")}</span>
    <strong>${escapeHtml(account.name)}</strong>
    <b class="${Number(account.balance_cents || 0) < 0 ? "is-negative" : ""}">${escapeHtml(euroFormatter.format(Number(account.balance_cents || 0) / 100))}</b>
  </article>`).join("") || '<div class="empty-state">Noch kein Konto angelegt.</div>';

  const visibleRecurring = accountId
    ? state.householdRecurring.filter((entry) => String(entry.account_id) === String(accountId))
    : state.householdRecurring;
  $("#mobileHouseholdRecurring").innerHTML = visibleRecurring.length
    ? visibleRecurring.map(householdRecurringCard).join("")
    : '<div class="empty-state">Keine wiederkehrenden Buchungen.</div>';
  $("#mobileHouseholdEntries").innerHTML = state.householdEntries.length
    ? state.householdEntries.map(householdEntryCard).join("")
    : '<div class="empty-state">In diesem Monat gibt es noch keine Buchungen.</div>';
  const monthLabel = new Date(`${month}-01T12:00:00`).toLocaleDateString("de-DE", { month: "long", year: "numeric" });
  $("#mobileHouseholdListTitle").textContent = monthLabel;
}

function shiftHouseholdMonth(offset) {
  const current = $("#mobileHouseholdMonth").value || isoDate(new Date()).slice(0, 7);
  const date = new Date(`${current}-01T12:00:00`);
  date.setMonth(date.getMonth() + offset);
  $("#mobileHouseholdMonth").value = isoDate(date).slice(0, 7);
  return loadHousehold();
}

async function loadMaraHistory() {
  const data = await fetchJson("/api/voice/chat/history");
  const messages = Array.isArray(data) ? data : (data.messages || data.history || []);
  const recent = messages.slice(-16);
  $("#maraLog").innerHTML = recent.length ? recent.map((message) => `<div class="message ${message.role === "user" ? "user" : "mara"}">${escapeHtml(message.text || message.content || "")}</div>`).join("") : '<div class="message mara">Ich bin da.</div>';
  $("#maraLog").scrollTop = $("#maraLog").scrollHeight;
}

function calendarDateLabel(value) {
  const date = new Date(`${String(value).slice(0, 10)}T12:00:00`);
  return date.toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
}

function calendarTimeLabel(event) {
  if (event.all_day) return "Ganztägig";
  const start = String(event.starts_at || "").slice(11, 16);
  const end = String(event.ends_at || "").slice(11, 16);
  return end ? `${start}–${end}` : start;
}

async function loadCalendar() {
  const start = isoDate(new Date());
  const endDate = new Date();
  endDate.setDate(endDate.getDate() + 42);
  const events = await fetchJson(`/api/calendar-events?start=${start}&end=${isoDate(endDate)}T23:59`);
  state.calendar = Array.isArray(events) ? events : [];
  let lastDay = "";
  $("#calendarList").innerHTML = state.calendar.map((event) => {
    const day = String(event.starts_at || "").slice(0, 10);
    const heading = day !== lastDay ? `<div class="calendar-day">${escapeHtml(calendarDateLabel(day))}</div>` : "";
    lastDay = day;
    return `${heading}<article class="calendar-item"><time>${escapeHtml(calendarTimeLabel(event))}</time><div><strong>${escapeHtml(event.title)}</strong><small>${escapeHtml(event.project || event.type || "Termin")}</small></div></article>`;
  }).join("") || '<div class="empty-state">In den nächsten sechs Wochen stehen keine Termine an.</div>';
}

function notebookColor(notebook) {
  const color = String(notebook?.color || "").trim();
  return /^#[0-9a-f]{6}$/i.test(color) ? color : "#d9783f";
}

function noteUpdated(value) {
  const date = new Date(value);
  if (!value || Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit" });
}

function renderNotebookTabs() {
  $("#notebookTabs").innerHTML = state.notebooks.map((book) => `
    <button class="notebook-tab${Number(book.id) === Number(state.selectedNotebookId) ? " is-active" : ""}" type="button" data-notebook-id="${book.id}" style="--book-color:${notebookColor(book)}">
      <span>${escapeHtml(book.name)}</span><em>${Number(book.note_count || 0)}</em>
    </button>`).join("");
  $("#noteNotebook").innerHTML = state.notebooks.map((book) => `<option value="${book.id}">${escapeHtml(book.name)}</option>`).join("");
}

function renderNotePages() {
  $("#notePageList").innerHTML = state.notePages.map((note) => `
    <button class="note-page-card" type="button" data-note-id="${note.id}">
      <span class="note-page-head"><strong>${note.pinned ? "● " : ""}${escapeHtml(note.title || "Neue Notiz")}</strong><time>${escapeHtml(noteUpdated(note.updated_at))}</time></span>
      <p>${escapeHtml(note.preview || "Leere Notiz")}</p>
      <small>${escapeHtml(state.noteTrash ? `Noch ${note.delete_days_left || 0} Tag${Number(note.delete_days_left) === 1 ? "" : "e"} wiederherstellbar` : [note.notebook_name, note.subcategory].filter(Boolean).join(" · "))}</small>
    </button>`).join("") || `<div class="empty-state">${state.noteTrash ? "Der Papierkorb ist leer." : "In diesem Notizbuch gibt es noch keine Notizen."}</div>`;
}

function renderNoteSubcategories() {
  const options = state.noteSubcategories.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("");
  $("#noteSubcategoryFilter").innerHTML = `<option value="">Alle Unterkategorien</option>${options}`;
  $("#noteSubcategoryFilter").value = state.selectedNoteSubcategory;
  $("#noteSubcategoryOptions").innerHTML = state.noteSubcategories.map((name) => `<option value="${escapeHtml(name)}"></option>`).join("");
}

async function loadNoteSubcategories() {
  const params = new URLSearchParams();
  if (state.selectedNotebookId !== null) params.set("notebook_id", String(state.selectedNotebookId));
  const data = await fetchJson(`/api/note-subcategories?${params}`);
  state.noteSubcategories = data.subcategories || [];
  if (state.selectedNoteSubcategory && !state.noteSubcategories.includes(state.selectedNoteSubcategory)) state.selectedNoteSubcategory = "";
  renderNoteSubcategories();
}

async function loadNotePages() {
  const params = new URLSearchParams();
  if (state.selectedNotebookId !== null) params.set("notebook_id", String(state.selectedNotebookId));
  const query = $("#noteSearch").value.trim();
  if (query) params.set("q", query);
  if (state.selectedNoteSubcategory) params.set("subcategory", state.selectedNoteSubcategory);
  if (state.noteTrash) params.set("trash", "1");
  const data = await fetchJson(`/api/note-pages?${params}`);
  state.notePages = data.notes || [];
  renderNotePages();
}

async function loadNotes() {
  const data = await fetchJson("/api/notebooks");
  state.notebooks = data.notebooks || [];
  if (state.selectedNotebookId === null && state.notebooks.length) state.selectedNotebookId = state.notebooks[0].id;
  renderNotebookTabs();
  await loadNoteSubcategories();
  await loadNotePages();
}

function showNotesBrowser() {
  $("#mobileNotesBrowser").hidden = false;
  $("#mobileNoteEditor").hidden = true;
  state.selectedNote = null;
  $("#notesSaveState").textContent = "";
}

async function openNote(noteId) {
  const data = await fetchJson(`/api/note-pages/${noteId}`);
  const note = data.note;
  state.selectedNote = note;
  $("#noteTitle").value = note.title || "";
  $("#noteNotebook").value = String(note.notebook_id);
  $("#noteSubcategory").value = note.subcategory || "";
  if (note.content_format === "rich") $("#noteContent").innerHTML = note.content || "";
  else $("#noteContent").textContent = note.content || "";
  const isDeleted = Boolean(note.deleted);
  $("#noteTitle").disabled = isDeleted;
  $("#noteNotebook").disabled = isDeleted;
  $("#noteSubcategory").disabled = isDeleted;
  $("#noteContent").contentEditable = isDeleted ? "false" : "true";
  $("#notesSave").hidden = isDeleted;
  $("#notesDelete").textContent = isDeleted ? "Wiederherstellen" : "Löschen";
  $("#mobileNotesBrowser").hidden = true;
  $("#mobileNoteEditor").hidden = false;
  $("#notesSaveState").textContent = "";
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function createNote() {
  const notebookId = state.selectedNotebookId || state.notebooks[0]?.id;
  if (!notebookId) return;
  const data = await fetchJson("/api/note-pages", { method: "POST", body: JSON.stringify({ notebook_id: notebookId, title: "Neue Notiz", content: "", subcategory: state.selectedNoteSubcategory }) });
  await loadNotes();
  await openNote(data.note.id);
  $("#noteTitle").focus();
  $("#noteTitle").select();
}

async function createNotebook() {
  const name = $("#notebookCreateName").value.trim();
  if (!name) return;
  const data = await fetchJson("/api/notebooks", {
    method: "POST",
    body: JSON.stringify({ name, color: $("#notebookCreateColor").value }),
  });
  state.selectedNotebookId = data.notebook.id;
  $("#notebookCreateDialog").close();
  $("#notebookCreateName").value = "";
  await loadNotes();
  toast(`Notizbuch „${data.notebook.name}“ angelegt.`);
}

function findTodo(todoId) {
  const id = Number(todoId);
  const todayTodo = state.today.find((todo) => Number(todo.id) === id);
  if (todayTodo) return todayTodo;
  for (const project of state.projects) {
    const todo = (project.todos || []).find((item) => Number(item.id) === id);
    if (todo) return todo;
  }
  return null;
}

function openTodoSchedule(todoId) {
  const todo = findTodo(todoId);
  if (!todo) return;
  state.selectedTodo = todo;
  $("#todoScheduleTitle").textContent = todo.text || "Termin setzen";
  $("#todoScheduleDate").value = todoScheduledDate(todo) || isoDate(new Date());
  $("#todoScheduleTime").value = todo.planned_time || "";
  $("#todoScheduleEndTime").value = todo.planned_end_time || "";
  $("#todoScheduleClear").hidden = !todoScheduledDate(todo);
  $("#todoScheduleDialog").showModal();
}

async function saveTodoSchedule(clear = false) {
  if (!state.selectedTodo?.id) return;
  const payload = clear ? { scheduled_date: "" } : {
    scheduled_date: $("#todoScheduleDate").value,
    planned_time: $("#todoScheduleTime").value,
    planned_end_time: $("#todoScheduleEndTime").value,
  };
  if (Boolean(payload.planned_time) !== Boolean(payload.planned_end_time)) {
    throw new Error("Bitte Start- und Endzeit gemeinsam angeben oder beide leer lassen.");
  }
  await fetchJson(`/api/todos/${state.selectedTodo.id}`, { method: "PATCH", body: JSON.stringify(payload) });
  $("#todoScheduleDialog").close();
  state.selectedTodo = null;
  if (state.view === "projects") await loadProjects();
  else await loadToday();
  toast(clear ? "Termin entfernt." : "Aufgabe eingeplant.");
}

async function saveNotes() {
  if (!state.selectedNote) return;
  clearTimeout(noteSaveTimer);
  noteSaveTimer = null;
  $("#notesSaveState").textContent = "Speichert …";
  const payload = {
    title: $("#noteTitle").value.trim() || "Neue Notiz",
    content: $("#noteContent").innerHTML,
    content_format: "rich",
    notebook_id: Number($("#noteNotebook").value),
    subcategory: $("#noteSubcategory").value.trim(),
    pinned: Boolean(state.selectedNote.pinned),
    archived: Boolean(state.selectedNote.archived),
  };
  const data = await fetchJson(`/api/note-pages/${state.selectedNote.id}`, { method: "PATCH", body: JSON.stringify(payload) });
  state.selectedNote = data.note;
  state.selectedNotebookId = data.note.notebook_id;
  $("#notesSaveState").textContent = "Gespeichert";
  setTimeout(() => { if ($("#notesSaveState").textContent === "Gespeichert") $("#notesSaveState").textContent = ""; }, 1300);
}

function queueNoteSave() {
  if (!state.selectedNote) return;
  $("#notesSaveState").textContent = "Ungespeichert";
  clearTimeout(noteSaveTimer);
  noteSaveTimer = setTimeout(() => saveNotes().catch((error) => toast(error.message || "Notiz konnte nicht gespeichert werden.")), 800);
}

async function deleteOrRestoreNote() {
  const note = state.selectedNote;
  if (!note) return;
  if (note.deleted) {
    await fetchJson(`/api/note-pages/${note.id}/restore`, { method: "POST" });
    showNotesBrowser();
    await loadNotes();
    toast("Notiz wiederhergestellt.");
    return;
  }
  if (!window.confirm(`„${note.title || "Neue Notiz"}“ in den Papierkorb verschieben? Die Notiz kann sieben Tage lang wiederhergestellt werden.`)) return;
  clearTimeout(noteSaveTimer);
  noteSaveTimer = null;
  await fetchJson(`/api/note-pages/${note.id}`, { method: "DELETE" });
  showNotesBrowser();
  await loadNotes();
  toast("Notiz liegt sieben Tage im Papierkorb.");
}

async function switchView(view) {
  state.view = view;
  $$("[data-view]").forEach((element) => element.classList.toggle("is-active", element.dataset.view === view));
  $$("[data-nav]").forEach((element) => element.classList.toggle("is-active", element.dataset.nav === view));
  const labels = { today: "Heute", projects: "Projekte", calendar: "Kalender", shopping: "Einkauf", household: "Haushalt", notes: "Notizbuch", pomodoro: "Tomatentimer", mara: "Mara" };
  $("#pageTitle").textContent = labels[view];
  try {
    if (view === "today") await loadToday();
    if (view === "projects") await loadProjects();
    if (view === "calendar") await loadCalendar();
    if (view === "shopping") await loadShopping();
    if (view === "household") await loadHousehold();
    if (view === "notes") await loadNotes();
    if (view === "mara") await loadMaraHistory();
    setConnection(true);
  } catch (error) {
    setConnection(false);
    toast(error.message || "HOMARA ist nicht erreichbar");
  }
}

function wireEvents() {
  $$('[data-close-dialog]').forEach((button) => button.addEventListener("click", () => button.closest("dialog").close()));
  $$("[data-nav]").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.nav)));
  $$("[data-open-view]").forEach((button) => button.addEventListener("click", () => switchView(button.dataset.openView)));
  $("#connectionState").addEventListener("click", () => switchView(state.view));
  $("#reloadProjects").addEventListener("click", () => switchView("projects"));
  $("#reloadCalendar").addEventListener("click", () => switchView("calendar"));
  $("#reloadHousehold").addEventListener("click", () => switchView("household"));
  $("#mobileHouseholdPrev").addEventListener("click", () => shiftHouseholdMonth(-1).catch((error) => toast(error.message || "Monat konnte nicht geladen werden.")));
  $("#mobileHouseholdNext").addEventListener("click", () => shiftHouseholdMonth(1).catch((error) => toast(error.message || "Monat konnte nicht geladen werden.")));
  $("#mobileHouseholdMonth").addEventListener("change", () => loadHousehold().catch((error) => toast(error.message || "Monat konnte nicht geladen werden.")));
  $("#mobileHouseholdAccountFilter").addEventListener("change", () => loadHousehold().catch((error) => toast(error.message || "Konto konnte nicht gefiltert werden.")));
  $("#mobileHouseholdEntryForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    try {
      await fetchJson("/api/household-entries", { method: "POST", body: JSON.stringify({
        type: $("#mobileHouseholdType").value,
        amount: $("#mobileHouseholdAmount").value,
        booked_on: $("#mobileHouseholdDate").value,
        account_id: Number($("#mobileHouseholdAccount").value),
        category: $("#mobileHouseholdCategory").value,
        description: $("#mobileHouseholdDescription").value.trim(),
      }) });
      $("#mobileHouseholdAmount").value = "";
      $("#mobileHouseholdDescription").value = "";
      await loadHousehold();
      toast("Buchung gespeichert.");
    } catch (error) {
      toast(error.message || "Buchung konnte nicht gespeichert werden.");
    }
  });
  $("#notesSave").addEventListener("click", () => saveNotes().catch((error) => toast(error.message || "Notiz konnte nicht gespeichert werden.")));
  $("#notesDelete").addEventListener("click", () => deleteOrRestoreNote().catch((error) => toast(error.message || "Notiz konnte nicht geändert werden.")));
  $("#noteCreate").addEventListener("click", () => createNote().catch((error) => toast(error.message || "Notiz konnte nicht angelegt werden.")));
  $("#notebookCreate").addEventListener("click", () => $("#notebookCreateDialog").showModal());
  $("#noteTrashToggle").addEventListener("click", async () => {
    state.noteTrash = !state.noteTrash;
    const button = $("#noteTrashToggle");
    button.setAttribute("aria-pressed", state.noteTrash ? "true" : "false");
    button.classList.toggle("is-active", state.noteTrash);
    await loadNotePages();
  });
  $("#notebookCreateForm").addEventListener("submit", (event) => {
    event.preventDefault();
    createNotebook().catch((error) => toast(error.message || "Notizbuch konnte nicht angelegt werden."));
  });
  $("#todoScheduleForm").addEventListener("submit", (event) => {
    event.preventDefault();
    saveTodoSchedule(false).catch((error) => toast(error.message || "Termin konnte nicht gespeichert werden."));
  });
  $("#todoScheduleClear").addEventListener("click", () => saveTodoSchedule(true).catch((error) => toast(error.message || "Termin konnte nicht entfernt werden.")));
  $("#noteBack").addEventListener("click", async () => {
    if (noteSaveTimer) await saveNotes();
    showNotesBrowser();
    await loadNotes();
  });
  $("#noteTitle").addEventListener("input", queueNoteSave);
  $("#noteContent").addEventListener("input", queueNoteSave);
  $("#noteSubcategory").addEventListener("input", queueNoteSave);
  $("#noteNotebook").addEventListener("change", queueNoteSave);
  $("#notebookTabs").addEventListener("click", async (event) => {
    const button = event.target.closest("[data-notebook-id]");
    if (!button) return;
    state.selectedNotebookId = Number(button.dataset.notebookId);
    state.selectedNoteSubcategory = "";
    renderNotebookTabs();
    await loadNoteSubcategories();
    await loadNotePages();
  });
  $("#notePageList").addEventListener("click", (event) => {
    const button = event.target.closest("[data-note-id]");
    if (button) openNote(Number(button.dataset.noteId)).catch((error) => toast(error.message || "Notiz konnte nicht geöffnet werden."));
  });
  let noteSearchTimer = null;
  $("#noteSearch").addEventListener("input", () => {
    clearTimeout(noteSearchTimer);
    noteSearchTimer = setTimeout(() => loadNotePages().catch((error) => toast(error.message || "Suche fehlgeschlagen.")), 250);
  });
  $("#noteSubcategoryFilter").addEventListener("change", () => {
    state.selectedNoteSubcategory = $("#noteSubcategoryFilter").value;
    loadNotePages().catch((error) => toast(error.message || "Filter konnte nicht geladen werden."));
  });

  $("#calendarAddForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const title = $("#calendarAddTitle").value.trim();
    const date = $("#calendarAddDate").value;
    if (!title || !date) return;
    try {
      await fetchJson("/api/calendar-events", { method: "POST", body: JSON.stringify({ title, starts_at: `${date}T00:00`, all_day: true, type: "event" }) });
      $("#calendarAddTitle").value = "";
      await loadCalendar();
      toast("Termin hinzugefügt.");
    } catch (error) {
      toast(error.message || "Termin konnte nicht gespeichert werden.");
    }
  });
  $("#nextActionStart").addEventListener("click", async () => {
    try {
      const task = state.planning?.next_action?.task || {};
      if (task.id) {
        localStorage.setItem("homara_pomo_focus_todo", JSON.stringify({ id: task.id, text: task.text || state.planning.next_action.title, project: task.project || "" }));
        document.dispatchEvent(new CustomEvent("homara:pomo-focus"));
      }
      await switchView("pomodoro");
      toast(task.text ? `Fokus: ${task.text}` : "Timer ist startklar.");
    } catch (error) {
      toast(error.message || "Der Schritt konnte nicht gestartet werden.");
    }
  });

  $("#nextActionDone").addEventListener("click", async () => {
    const button = $("#nextActionDone");
    const action = state.planning?.next_action || {};
    const task = action.task || {};
    if (action.kind !== "task" || !task.id) return;
    button.disabled = true;
    try {
      await fetchJson(`/api/todos/${task.id}`, { method: "PATCH", body: JSON.stringify({ done: true }) });
      toast(`${task.text || action.title || "Aufgabe"} ist erledigt.`);
      await loadToday();
    } catch (error) {
      toast(error.message || "Die Aufgabe konnte nicht erledigt werden.");
    } finally {
      button.disabled = false;
    }
  });

  $("#todayTasks").addEventListener("change", async (event) => {
    const card = event.target.closest("[data-todo-id]");
    if (!card || !event.target.matches(".todo-done")) return;
    await fetchJson(`/api/todos/${card.dataset.todoId}`, { method: "PATCH", body: JSON.stringify({ done: event.target.checked }) });
    await loadToday();
  });
  $("#todayTasks").addEventListener("click", (event) => {
    const button = event.target.closest('[data-action="plan-todo"]');
    if (button) openTodoSchedule(button.closest("[data-todo-id]").dataset.todoId);
  });

  $("#todayAddForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#todayAddText");
    const text = input.value.trim();
    if (!text) return;
    await fetchJson("/api/todos/week", { method: "POST", body: JSON.stringify({ text, week_start: isoDate(startOfWeek(new Date())), day: todayIndex() }) });
    input.value = "";
    await loadToday();
  });

  $("#projectList").addEventListener("change", async (event) => {
    const item = event.target.closest("[data-todo-id]");
    if (!item || !event.target.matches(".todo-done")) return;
    await fetchJson(`/api/todos/${item.dataset.todoId}`, { method: "PATCH", body: JSON.stringify({ done: event.target.checked }) });
    await loadProjects();
  });
  $("#projectList").addEventListener("click", (event) => {
    const button = event.target.closest('[data-action="plan-todo"]');
    if (button) openTodoSchedule(button.closest("[data-todo-id]").dataset.todoId);
  });

  $("#projectList").addEventListener("submit", async (event) => {
    const form = event.target.closest(".project-add");
    if (!form) return;
    event.preventDefault();
    const card = form.closest("[data-project-id]");
    const input = $("input", form);
    const text = input.value.trim();
    if (!text) return;
    await fetchJson(`/api/projects/${card.dataset.projectId}/todos`, { method: "POST", body: JSON.stringify({ text }) });
    await loadProjects();
  });

  $("#shoppingAddForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#shoppingAddText");
    const text = input.value.trim();
    if (!text) return;
    await fetchJson("/api/shopping-items", { method: "POST", body: JSON.stringify({
      text,
      rubric: $("#shoppingAddRubric").value,
      store: $("#shoppingAddStore").value.trim(),
      planned_cost: $("#shoppingAddCost").value,
    }) });
    input.value = "";
    $("#shoppingAddStore").value = "";
    $("#shoppingAddCost").value = "";
    await loadShopping();
  });

  $("#mobileShoppingStoreFilter").addEventListener("change", async (event) => {
    mobileShoppingStoreFilter = event.target.value || "__all__";
    localStorage.setItem("homara-mobile-shopping-store-filter", mobileShoppingStoreFilter);
    await loadShopping();
  });

  $("#shoppingList").addEventListener("change", async (event) => {
    const card = event.target.closest("[data-shopping-id]");
    if (!card) return;
    await fetchJson(`/api/shopping-items/${card.dataset.shoppingId}`, { method: "PATCH", body: JSON.stringify({ done: event.target.checked }) });
    await loadShopping();
  });

  $("#maraForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const input = $("#maraText");
    const text = input.value.trim();
    if (!text) return;
    $("#maraLog").insertAdjacentHTML("beforeend", `<div class="message user">${escapeHtml(text)}</div><div class="message mara" id="maraTyping">Mara denkt …</div>`);
    input.value = "";
    try {
      const data = await fetchJson("/api/voice/chat", { method: "POST", body: JSON.stringify({ text }) });
      $("#maraTyping").textContent = data.reply || "Ich bin da.";
      const result = data.action_result || null;
      if (result?.status) $("#maraTyping").classList.add(`action-${result.status === "applied" ? "applied" : result.status === "failed" ? "failed" : "pending"}`);
      if (result?.status === "applied") {
        await Promise.allSettled([loadToday(), loadProjects(), loadCalendar(), loadNotes()]);
        toast("Änderung gespeichert und neu geladen.");
      } else if (result?.status === "failed") {
        toast(result.error || "Die Änderung wurde nicht gespeichert.");
      }
    } catch (error) {
      $("#maraTyping").textContent = error.message || "Mara ist gerade nicht erreichbar.";
    }
    $("#maraTyping").removeAttribute("id");
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const today = new Date();
  $("#calendarAddDate").value = isoDate(today);
  $("#mobileHouseholdDate").value = isoDate(today);
  $("#mobileHouseholdMonth").value = isoDate(today).slice(0, 7);
  $("#todayLabel").textContent = today.toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
  const updateClock = () => {
    const now = new Date();
    $("#mobileClock").textContent = now.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
    const hour = now.getHours();
    $("#mobileGreeting").textContent = hour < 11 ? "Guten Morgen" : hour < 18 ? "Guten Tag" : "Guten Abend";
  };
  updateClock();
  setInterval(updateClock, 15000);
  wireEvents();
  initPomodoro();
  switchView("today");
});
