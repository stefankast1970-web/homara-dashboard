const DOW = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];
const TYPE_LABELS = {
  event: "Termin",
  birthday: "Geburtstag",
  workday: "Arbeit",
  holiday: "Feiertag",
  vacation: "Urlaub",
  focusblock: "Fokusblock",
};

let _inited = false;
let _timer = null;
let visibleMonth = startOfMonth(new Date());
let weekStart = startOfWeek(new Date());
let monthEvents = [];
let weekTodos = [];
let editingEventId = null;
let aiTaskPreview = [];

function startOfMonth(d) {
  return new Date(d.getFullYear(), d.getMonth(), 1);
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

function monIndex(jsDay) {
  return (jsDay + 6) % 7;
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

function isoDate(d) {
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
}

function dateFromIso(value) {
  const [year, month, day] = String(value || "").split("-").map(Number);
  if (!year || !month || !day) return null;
  return new Date(year, month - 1, day);
}

function formatShortDate(d) {
  return d.toLocaleDateString("de-DE", { day: "2-digit", month: "2-digit" });
}

function weekNumber(d) {
  const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayNum = x.getUTCDay() || 7;
  x.setUTCDate(x.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(x.getUTCFullYear(), 0, 1));
  return Math.ceil((((x - yearStart) / 86400000) + 1) / 7);
}

function eventDateKey(event) {
  return String(event.starts_at || "").slice(0, 10);
}

function eventTime(event) {
  if (event.all_day) return "";
  const value = String(event.starts_at || "");
  if (!value.includes("T") && !value.includes(" ")) return "";
  return value.slice(11, 16);
}

function eventTimeRange(event) {
  const start = eventTime(event);
  if (!start) return "";

  const endValue = String(event.ends_at || "");
  if (!endValue.includes("T") && !endValue.includes(" ")) return start;

  const end = endValue.slice(11, 16);
  return end ? `${start} - ${end}` : start;
}

function eventById(id) {
  return monthEvents.find((event) => Number(event.id) === Number(id)) || null;
}

function currentEditingEvent() {
  return editingEventId ? eventById(editingEventId) : null;
}

async function fetchJson(url) {
  const res = await fetch(url, { cache: "no-store" });
  const data = await res.json().catch(() => []);
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function sendJson(url, opts) {
  const res = await fetch(url, {
    ...opts,
    headers: { "Content-Type": "application/json", ...(opts?.headers || {}) },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    err.data = data;
    throw err;
  }
  return data;
}

async function loadMonthEvents() {
  const monthOffset = monIndex(visibleMonth.getDay());
  const monthGridStart = addDays(visibleMonth, -monthOffset);
  const monthGridEnd = addDays(monthGridStart, 41);
  const weekEnd = addDays(weekStart, 6);

  const startDate = monthGridStart < weekStart ? monthGridStart : weekStart;
  const endDate = monthGridEnd > weekEnd ? monthGridEnd : weekEnd;

  const start = isoDate(startDate);
  const end = `${isoDate(endDate)}T23:59`;
  monthEvents = await fetchJson(`/api/calendar-events?start=${start}&end=${end}`);
}

async function loadWeekTodos() {
  const data = await fetchJson(`/api/todos/week?week_start=${isoDate(weekStart)}`);
  weekTodos = Array.isArray(data.todos) ? data.todos : [];
}

function eventsByDate() {
  return monthEvents.reduce((acc, event) => {
    const key = eventDateKey(event);
    if (!key) return acc;
    acc[key] = acc[key] || [];
    acc[key].push(event);
    return acc;
  }, {});
}

function renderCalendarMonth() {
  const titleEl = document.getElementById("calTitle");
  const gridEl = document.getElementById("calGrid");
  if (!titleEl || !gridEl) return;

  const now = new Date();
  const byDate = eventsByDate();

  titleEl.textContent = visibleMonth.toLocaleDateString("de-DE", {
    month: "long",
    year: "numeric",
  });

  gridEl.innerHTML = "";

  const kwHead = document.createElement("div");
  kwHead.className = "cal-dow cal-kw-head";
  kwHead.textContent = "KW";
  gridEl.appendChild(kwHead);

  DOW.forEach((d) => {
    const el = document.createElement("div");
    el.className = "cal-dow";
    el.textContent = d;
    gridEl.appendChild(el);
  });

  const offset = monIndex(visibleMonth.getDay());
  const firstCellDate = new Date(visibleMonth);
  firstCellDate.setDate(visibleMonth.getDate() - offset);

  for (let week = 0; week < 6; week++) {
    const weekDate = addDays(firstCellDate, week * 7);
    const kwCell = document.createElement("div");
    kwCell.className = "cal-week-number";
    kwCell.textContent = weekNumber(weekDate);
    gridEl.appendChild(kwCell);

    for (let day = 0; day < 7; day++) {
      const i = week * 7 + day;
    const d = new Date(firstCellDate);
    d.setDate(firstCellDate.getDate() + i);

    const key = isoDate(d);
    const dayEvents = byDate[key] || [];
    const cell = document.createElement("div");
    cell.className = "cal-day";
    cell.innerHTML = `<span>${pad2(d.getDate())}</span>`;

    if (d.getMonth() !== visibleMonth.getMonth()) cell.classList.add("muted");

    const isToday =
      d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();
    if (isToday) cell.classList.add("today");

    if (dayEvents.length) {
      const dots = document.createElement("div");
      dots.className = "cal-markers";
      dayEvents.slice(0, 3).forEach((event) => {
        const dot = document.createElement("span");
        dot.className = `cal-marker type-${event.type || "event"}`;
        dots.appendChild(dot);
      });
      cell.appendChild(dots);
    }

    gridEl.appendChild(cell);
    }
  }
}

function renderWeekList() {
  const rangeEl = document.getElementById("calWeekRange");
  const currentBtn = document.getElementById("calCurrentWeek");
  const listEl = document.getElementById("calWeekList");
  if (!rangeEl || !listEl) return;

  const end = addDays(weekStart, 6);
  if (currentBtn) currentBtn.textContent = `KW ${weekNumber(weekStart)}`;
  rangeEl.textContent = `${formatShortDate(weekStart)} - ${formatShortDate(end)}`;

  const byDate = eventsByDate();
  const rows = [];
  for (let i = 0; i < 7; i++) {
    const d = addDays(weekStart, i);
    const key = isoDate(d);
    const items = byDate[key] || [];
    items.forEach((event) => {
      const type = event.type || "event";
      const time = eventTimeRange(event);
      const project = String(event.project || "").trim();
      const focusTodos = type === "focusblock" && project
        ? todosForProject(project)
        : [];
      const focusList = focusTodos.length
        ? `<ul class="cal-focus-todos">${focusTodos.slice(0, 4).map((todo) => `<li>${escapeHtml(todo.text)}</li>`).join("")}</ul>`
        : "";
      rows.push(`
        <button class="cal-week-item type-${type}" type="button" data-event-id="${event.id}">
          <div class="cal-week-date">${DOW[i]} ${formatShortDate(d)}</div>
          <div class="cal-week-entry">
            <strong>${escapeHtml(event.title)}</strong>
            ${time ? `<em>${time}</em>` : ""}
            ${project && type === "focusblock" ? `<span>${escapeHtml(project)}</span>` : ""}
            ${focusList}
          </div>
        </button>
      `);
    });
  }

  listEl.innerHTML = rows.length ? rows.join("") : '<div class="cal-week-empty">Keine Termine in dieser Woche</div>';
}

function todosForProject(project) {
  const needle = String(project || "").trim().toLowerCase();
  if (!needle) return [];
  return weekTodos.filter((todo) => {
    const todoProject = String(todo.project || "").trim().toLowerCase();
    const done = todo.status === "done" || todo.done;
    return todoProject === needle && !done;
  });
}

function escapeHtml(s) {
  return String(s || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function minutesToTime(totalMinutes) {
  const h = Math.floor(totalMinutes / 60);
  const m = totalMinutes % 60;
  return `${pad2(h)}:${pad2(m)}`;
}

function timeToMinutes(value) {
  const [h, m] = String(value || "").split(":").map(Number);
  if (Number.isNaN(h) || Number.isNaN(m)) return 0;
  return h * 60 + m;
}

function setCalendarStatus(text) {
  const el = document.getElementById("calEventStatus");
  if (el) el.textContent = text || "";
}

function openCalendarModal(dateValue = isoDate(new Date())) {
  editingEventId = null;
  resetCalendarForm(dateValue);
  const modal = document.getElementById("calModal");
  if (!modal) return;

  modal.classList.remove("hidden");
  modal.setAttribute("aria-hidden", "false");
  setCalendarStatus("");

  window.setTimeout(() => document.getElementById("calEventTitle")?.focus(), 0);
}

function openCalendarEditModal(event) {
  if (!event) return;
  editingEventId = Number(event.id);
  resetCalendarForm(eventDateKey(event));

  const title = document.getElementById("calModalTitle");
  if (title) title.textContent = "Termin bearbeiten";
  const deleteBtn = document.getElementById("calDeleteEvent");
  if (deleteBtn) deleteBtn.classList.remove("hidden");

  const fields = {
    calEventTitle: event.title || "",
    calEventType: event.type || "event",
    calEventProject: event.project || "",
    calEventDate: eventDateKey(event),
    calEventRepeats: event.repeats || "none",
    calEventNotes: event.notes || "",
  };
  Object.entries(fields).forEach(([id, value]) => {
    const el = document.getElementById(id);
    if (el) el.value = value;
  });

  const allDay = document.getElementById("calEventAllDay");
  if (allDay) allDay.checked = Boolean(event.all_day);

  const startTime = document.getElementById("calEventStartTime");
  if (startTime) startTime.value = event.all_day ? "" : String(event.starts_at || "").slice(11, 16);
  const endTime = document.getElementById("calEventEndTime");
  if (endTime) endTime.value = event.all_day ? "" : String(event.ends_at || "").slice(11, 16);

  updateTimeInputs();
  updateRepeatInputs();
  updateAiPanel();

  const modal = document.getElementById("calModal");
  if (!modal) return;
  modal.classList.remove("hidden");
  modal.setAttribute("aria-hidden", "false");
  window.setTimeout(() => document.getElementById("calEventTitle")?.focus(), 0);
}

function closeCalendarModal() {
  const modal = document.getElementById("calModal");
  if (!modal) return;
  modal.classList.add("hidden");
  modal.setAttribute("aria-hidden", "true");
}

function updateTimeInputs() {
  const allDay = document.getElementById("calEventAllDay")?.checked ?? true;
  const row = document.getElementById("calTimeRow");
  if (row) row.classList.toggle("hidden", allDay);
}

function checkedRepeatDays() {
  return Array.from(document.querySelectorAll("#calRepeatDays input[type='checkbox']:checked"))
    .map((input) => Number(input.value))
    .filter((day) => day >= 0 && day <= 6)
    .sort((a, b) => a - b);
}

function setDefaultRepeatDay() {
  const dateValue = document.getElementById("calEventDate")?.value || "";
  const date = dateFromIso(dateValue);
  const boxes = Array.from(document.querySelectorAll("#calRepeatDays input[type='checkbox']"));
  if (!date || !boxes.length || checkedRepeatDays().length) return;

  const day = monIndex(date.getDay());
  boxes.forEach((box) => {
    box.checked = Number(box.value) === day;
  });
}

function updateRepeatInputs() {
  const repeats = document.getElementById("calEventRepeats")?.value || "none";
  const options = document.getElementById("calRepeatOptions");
  if (options) options.classList.toggle("hidden", repeats !== "weekly");
  if (repeats === "weekly") setDefaultRepeatDay();
}

function updateTypeInputs() {
  const type = document.getElementById("calEventType")?.value || "event";
  const allDay = document.getElementById("calEventAllDay");
  if (type === "focusblock" && allDay?.checked) {
    allDay.checked = false;
    updateTimeInputs();
  }
  updateAiPanel();
}

function updateAiPanel() {
  const panel = document.getElementById("calAiPanel");
  if (!panel) return;
  const type = document.getElementById("calEventType")?.value || "event";
  const allDay = document.getElementById("calEventAllDay")?.checked ?? true;
  const visible = Boolean(editingEventId && type === "focusblock" && !allDay);
  panel.classList.toggle("hidden", !visible);
  if (!visible) resetAiPlanner();
}

function resetAiPlanner() {
  aiTaskPreview = [];
  const preview = document.getElementById("calAiPreview");
  if (preview) {
    preview.classList.add("hidden");
    preview.innerHTML = "";
  }
  document.getElementById("calAiApplyBtn")?.classList.add("hidden");
}

function resetCalendarForm(dateValue = isoDate(new Date())) {
  const fields = {
    calEventTitle: "",
    calEventType: "event",
    calEventProject: "",
    calEventDate: dateValue,
    calEventStartTime: "",
    calEventEndTime: "",
    calEventRepeats: "none",
    calEventNotes: "",
  };
  Object.entries(fields).forEach(([id, value]) => {
    const el = document.getElementById(id);
    if (el) el.value = value;
  });
  const allDay = document.getElementById("calEventAllDay");
  if (allDay) allDay.checked = true;
  document.querySelectorAll("#calRepeatDays input[type='checkbox']").forEach((input) => {
    input.checked = false;
  });
  const repeatCount = document.getElementById("calRepeatCount");
  if (repeatCount) repeatCount.value = "1";
  const title = document.getElementById("calModalTitle");
  if (title) title.textContent = "Termin hinzufügen";
  const deleteBtn = document.getElementById("calDeleteEvent");
  if (deleteBtn) deleteBtn.classList.add("hidden");
  resetAiPlanner();
  updateAiPanel();
  updateTimeInputs();
  updateRepeatInputs();
  setCalendarStatus("");
}

function eventPayloadForDate(date, fields) {
  const day = isoDate(date);
  return {
    title: fields.title,
    type: fields.type,
    project: fields.project,
    starts_at: fields.allDay ? day : `${day}T${fields.startTime}`,
    ends_at: fields.allDay ? day : `${day}T${fields.endTime}`,
    all_day: fields.allDay,
    repeats: fields.repeats,
    notes: fields.notes,
  };
}

function buildCalendarPayloads(fields) {
  if (fields.repeats !== "weekly") {
    const date = dateFromIso(fields.date);
    return date ? [eventPayloadForDate(date, fields)] : [];
  }

  const days = checkedRepeatDays();
  if (!days.length) {
    setCalendarStatus("Bitte mindestens einen Wochentag auswählen.");
    return [];
  }

  const baseDate = dateFromIso(fields.date);
  if (!baseDate) return [];

  const weeksRaw = Number(document.getElementById("calRepeatCount")?.value || 1);
  const weeks = Math.max(1, Math.min(52, Math.floor(weeksRaw || 1)));
  const baseWeek = startOfWeek(baseDate);
  const payloads = [];

  for (let week = 0; week < weeks; week += 1) {
    days.forEach((day) => {
      payloads.push(eventPayloadForDate(addDays(baseWeek, week * 7 + day), fields));
    });
  }

  return payloads;
}

async function saveCalendarEvent() {
  const title = document.getElementById("calEventTitle")?.value.trim() || "";
  const type = document.getElementById("calEventType")?.value || "event";
  const project = document.getElementById("calEventProject")?.value.trim() || "";
  const date = document.getElementById("calEventDate")?.value || "";
  const allDay = document.getElementById("calEventAllDay")?.checked ?? true;
  const startTime = document.getElementById("calEventStartTime")?.value || "";
  const endTime = document.getElementById("calEventEndTime")?.value || "";
  const repeats = document.getElementById("calEventRepeats")?.value || "none";
  const notes = document.getElementById("calEventNotes")?.value.trim() || "";

  if ((!title && !(type === "focusblock" && project)) || !date) {
    setCalendarStatus("Titel und Datum sind Pflicht.");
    return;
  }
  if (!allDay && (!startTime || !endTime)) {
    setCalendarStatus("Start und Ende sind Pflicht.");
    return;
  }

  const fields = {
    title: title || project,
    type,
    project,
    date,
    startTime,
    endTime,
    allDay,
    repeats,
    notes,
  };
  const editDate = dateFromIso(fields.date);
  const payloads = editingEventId
    ? (editDate ? [eventPayloadForDate(editDate, fields)] : [])
    : buildCalendarPayloads(fields);
  if (!payloads.length) return;

  try {
    setCalendarStatus(payloads.length === 1 ? "Speichere..." : `Speichere ${payloads.length} Termine...`);
    if (editingEventId) {
      await sendJson(`/api/calendar-events/${editingEventId}`, {
        method: "PATCH",
        body: JSON.stringify(payloads[0]),
      });
    } else if (payloads.length === 1) {
      await sendJson("/api/calendar-events", {
        method: "POST",
        body: JSON.stringify(payloads[0]),
      });
    } else {
      await sendJson("/api/calendar-events/bulk", {
        method: "POST",
        body: JSON.stringify({ events: payloads }),
      });
    }
    resetCalendarForm();
    editingEventId = null;
    closeCalendarModal();
    await refreshCalendar();
  } catch (e) {
    const conflict = e.data?.conflict;
    if (conflict) {
      setCalendarStatus(`Ueberschneidung mit: ${conflict.title} (${String(conflict.starts_at).slice(11, 16)} - ${String(conflict.ends_at).slice(11, 16)})`);
    } else {
      setCalendarStatus(e.message || "Speichern fehlgeschlagen.");
    }
  }
}

async function deleteCalendarEvent() {
  if (!editingEventId) return;
  if (!window.confirm("Diesen Termin wirklich löschen?")) return;
  try {
    setCalendarStatus("Lösche...");
    await sendJson(`/api/calendar-events/${editingEventId}`, { method: "DELETE" });
    editingEventId = null;
    resetCalendarForm();
    closeCalendarModal();
    await refreshCalendar();
  } catch (e) {
    setCalendarStatus(e.message || "Löschen fehlgeschlagen.");
  }
}

function buildPreviewTasks(tasks, event) {
  const start = timeToMinutes(String(event.starts_at || "").slice(11, 16));
  const blockEnd = timeToMinutes(String(event.ends_at || "").slice(11, 16));
  let cursor = start;
  return tasks.map((task) => {
    const duration = Math.max(1, Number(task.duration_minutes || 0));
    const end = Math.min(cursor + duration, blockEnd);
    const item = {
      text: String(task.text || "").trim(),
      planned_time: minutesToTime(cursor),
      planned_end_time: minutesToTime(end),
      duration_minutes: end - cursor,
    };
    cursor = end;
    return item;
  }).filter((task) => task.text && task.duration_minutes > 0);
}

function renderAiPreview() {
  const preview = document.getElementById("calAiPreview");
  const apply = document.getElementById("calAiApplyBtn");
  if (!preview || !apply) return;
  if (!aiTaskPreview.length) {
    preview.classList.add("hidden");
    apply.classList.add("hidden");
    preview.innerHTML = "";
    return;
  }
  preview.innerHTML = `
    <div class="cal-ai-preview-title">Vorschlag</div>
    <ul>
      ${aiTaskPreview.map((task) => `
        <li><strong>${escapeHtml(task.planned_time)}-${escapeHtml(task.planned_end_time)}</strong> ${escapeHtml(task.text)}</li>
      `).join("")}
    </ul>
  `;
  preview.classList.remove("hidden");
  apply.classList.remove("hidden");
}

async function planAiTasks() {
  const event = currentEditingEvent();
  const prompt = document.getElementById("calAiPrompt")?.value.trim() || "";
  if (!event || event.type !== "focusblock") {
    setCalendarStatus("Bitte zuerst einen Fokusblock speichern und bearbeiten.");
    return;
  }
  if (!prompt) {
    setCalendarStatus("Beschreibung fuer die KI fehlt.");
    return;
  }
  try {
    setCalendarStatus("KI plant...");
    const data = await sendJson(`/api/focusblocks/${event.id}/plan-tasks`, {
      method: "POST",
      body: JSON.stringify({ description: prompt }),
    });
    aiTaskPreview = buildPreviewTasks(data.tasks || [], event);
    renderAiPreview();
    setCalendarStatus("");
  } catch (e) {
    setCalendarStatus(e.message || "KI-Planung fehlgeschlagen.");
  }
}

async function applyAiTasks() {
  const event = currentEditingEvent();
  if (!event || !aiTaskPreview.length) return;
  const project = String(event.project || event.title || "").trim();
  const date = eventDateKey(event);
  const day = dateFromIso(date);
  const week = day ? startOfWeek(day) : null;
  if (!project || !week) {
    setCalendarStatus("Projekt oder Datum fehlt.");
    return;
  }

  try {
    setCalendarStatus(`Speichere ${aiTaskPreview.length} Tasks...`);
    for (const task of aiTaskPreview) {
      await sendJson("/api/todos/week", {
        method: "POST",
        body: JSON.stringify({
          text: task.text,
          project,
          planned_time: task.planned_time,
          planned_end_time: task.planned_end_time,
          day: monIndex(day.getDay()),
          week_start: isoDate(week),
        }),
      });
    }
    resetAiPlanner();
    document.getElementById("calAiPrompt").value = "";
    await refreshCalendar();
    setCalendarStatus("Tasks uebernommen.");
  } catch (e) {
    setCalendarStatus(e.message || "Tasks konnten nicht gespeichert werden.");
  }
}

async function refreshCalendar() {
  await Promise.all([loadMonthEvents(), loadWeekTodos()]);
  renderCalendarMonth();
  renderWeekList();
}

function setWeek(nextStart) {
  weekStart = startOfWeek(nextStart);
  visibleMonth = startOfMonth(weekStart);
  refreshCalendar().catch((e) => console.warn("Calendar refresh failed:", e));
}

export function initCalendarMonth() {
  if (!document.getElementById("calGrid") || !document.getElementById("calTitle")) return;
  if (_inited) return;
  _inited = true;

  document.getElementById("calPrevWeek")?.addEventListener("click", () => setWeek(addDays(weekStart, -7)));
  document.getElementById("calCurrentWeek")?.addEventListener("click", () => setWeek(new Date()));
  document.getElementById("calNextWeek")?.addEventListener("click", () => setWeek(addDays(weekStart, 7)));
  document.getElementById("calOpenModal")?.addEventListener("click", () => openCalendarModal(isoDate(weekStart)));
  document.getElementById("calCloseModal")?.addEventListener("click", closeCalendarModal);
  document.getElementById("calEventAllDay")?.addEventListener("change", updateTimeInputs);
  document.getElementById("calEventAllDay")?.addEventListener("change", updateAiPanel);
  document.getElementById("calEventType")?.addEventListener("change", updateTypeInputs);
  document.getElementById("calEventRepeats")?.addEventListener("change", updateRepeatInputs);
  document.getElementById("calEventDate")?.addEventListener("change", () => {
    document.querySelectorAll("#calRepeatDays input[type='checkbox']").forEach((input) => {
      input.checked = false;
    });
    updateRepeatInputs();
  });
  document.getElementById("calSaveEvent")?.addEventListener("click", saveCalendarEvent);
  document.getElementById("calDeleteEvent")?.addEventListener("click", deleteCalendarEvent);
  document.getElementById("calAiPlanBtn")?.addEventListener("click", planAiTasks);
  document.getElementById("calAiApplyBtn")?.addEventListener("click", applyAiTasks);
  document.getElementById("calWeekList")?.addEventListener("click", (e) => {
    const item = e.target.closest("[data-event-id]");
    if (!item) return;
    openCalendarEditModal(eventById(item.dataset.eventId));
  });
  document.getElementById("calModal")?.addEventListener("click", (e) => {
    if (e.target?.dataset?.action === "close-calendar-modal") closeCalendarModal();
  });
  window.addEventListener("homara:calendar-changed", () => {
    refreshCalendar().catch((e) => console.warn("Calendar refresh failed:", e));
  });
  window.addEventListener("homara:todos-changed", () => {
    refreshCalendar().catch((e) => console.warn("Calendar todo refresh failed:", e));
  });

  resetCalendarForm();
  refreshCalendar().catch((e) => console.warn("Calendar load failed:", e));

  if (!_timer) {
    _timer = setInterval(() => refreshCalendar().catch(() => {}), 10 * 60 * 1000);
  }
}
