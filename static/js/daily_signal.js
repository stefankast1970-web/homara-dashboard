// static/js/daily_signal.js
// Daily Signal (Gestaltungsindex) Modul für HOMARA (ES Module)

const $ = (sel, root = document) => root.querySelector(sel);

function fmtIdx(x) {
  if (x === null || x === undefined) return "–";
  const n = Number(x);
  if (Number.isNaN(n)) return "–";
  return (n > 0 ? "+" : "") + n.toFixed(1);
}

function fmtPct(x) {
  if (x === null || x === undefined) return "–";
  const n = Number(x);
  if (Number.isNaN(n)) return "–";
  return Math.round(n * 100) + " %";
}

function clamp03(v) {
  const n = Number(v);
  if (Number.isNaN(n)) return 0;
  return Math.max(0, Math.min(3, Math.trunc(n)));
}

function setText(el, txt) {
  if (el) el.textContent = txt;
}


function clear(el) {
  if (el) el.innerHTML = "";
}

function statusLabel(status) {
  const labels = {
    open: "offen",
    in_progress: "aktiv",
    waiting: "wartet",
    blocked: "blockiert",
    done: "fertig"
  };
  return labels[status] || status || "offen";
}

function taskWhen(task) {
  if (task.planned_time && task.planned_end_time) {
    return `${task.planned_time}-${task.planned_end_time}`;
  }
  return task.planned_time || "";
}

function formatMinutes(minutes) {
  const n = Number(minutes || 0);
  if (!n) return "0 min";
  if (n < 60) return `${n} min`;
  const h = Math.floor(n / 60);
  const m = n % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}

function makeEmpty(text) {
  const el = document.createElement("div");
  el.className = "signal-empty";
  el.textContent = text;
  return el;
}

function renderTask(parent, task) {
  const item = document.createElement("div");
  item.className = "signal-list-item";

  const main = document.createElement("div");
  main.className = "signal-list-main";
  main.textContent = task.text || "Aufgabe";

  const meta = document.createElement("div");
  meta.className = "signal-list-meta";
  const bits = [taskWhen(task), task.project, statusLabel(task.status)].filter(Boolean);
  meta.textContent = bits.join(" | ");

  item.append(main, meta);
  parent.appendChild(item);
}

function renderEvent(parent, event) {
  const item = document.createElement("div");
  item.className = "signal-list-item";

  const main = document.createElement("div");
  main.className = "signal-list-main";
  main.textContent = event.title || "Termin";

  const meta = document.createElement("div");
  meta.className = "signal-list-meta";
  const bits = [event.when, event.project, event.type].filter(Boolean);
  meta.textContent = bits.join(" | ");

  item.append(main, meta);
  parent.appendChild(item);
}

function renderDailyOverview(data, els) {
  const overview = data?.overview || {};
  const today = overview.today || {};
  const todayItems = [
    ...(today.events || []).map((item) => ({ type: "event", item })),
    ...(today.tasks || []).map((item) => ({ type: "task", item }))
  ];

  clear(els.todayList);
  clear(els.projectList);
  clear(els.nextList);

  setText(els.todayCount, `${todayItems.length} Punkte`);
  if (!todayItems.length) {
    els.todayList?.appendChild(makeEmpty("Heute ist noch nichts geplant."));
  } else {
    todayItems.forEach((entry) => {
      if (entry.type === "event") renderEvent(els.todayList, entry.item);
      else renderTask(els.todayList, entry.item);
    });
  }

  const projects = overview.projects || [];
  setText(els.projectCount, `${projects.length} aktiv`);
  if (!projects.length) {
    els.projectList?.appendChild(makeEmpty("Noch keine Projektdaten."));
  } else {
    projects.forEach((project) => {
      const item = document.createElement("div");
      item.className = "signal-project-item";

      const top = document.createElement("div");
      top.className = "signal-project-top";
      const name = document.createElement("strong");
      name.textContent = project.name || "Projekt";
      const progress = document.createElement("span");
      progress.textContent = `${project.progress || 0} %`;
      top.append(name, progress);

      const bar = document.createElement("div");
      bar.className = "signal-progress";
      const fill = document.createElement("span");
      fill.style.width = `${Math.max(0, Math.min(100, Number(project.progress || 0)))}%`;
      bar.appendChild(fill);

      const meta = document.createElement("div");
      meta.className = "signal-list-meta";
      const blocked = Number(project.blocked_tasks || 0);
      const bits = [
        `${project.open_tasks || 0} offen`,
        `${project.done_tasks || 0}/${project.total_tasks || 0} fertig`,
        formatMinutes(project.focus_minutes),
        blocked ? `${blocked} blockiert` : ""
      ].filter(Boolean);
      meta.textContent = bits.join(" | ");

      item.append(top, bar, meta);
      els.projectList?.appendChild(item);
    });
  }

  const next = overview.next_tasks || [];
  setText(els.nextCount, `${next.length} offen`);
  if (!next.length) {
    els.nextList?.appendChild(makeEmpty("Keine offenen naechsten Schritte."));
  } else {
    next.forEach((task) => renderTask(els.nextList, task));
  }
}

function firstImpulseLine(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.trim())
    .find(Boolean) || "Daily Signal bereit.";
}

async function renderHomeSignal() {
  const homeText = $("#dailySignalHomeText");
  const nextTitle = $("#nextActionHomeTitle");
  const nextText = $("#nextActionHomeText");
  const nextStatus = $("#nextActionHomeStatus");
  if (!homeText && !nextTitle && !nextText) return;

  try {
    if (homeText) {
      setText(homeText, "Lade Tageslage...");
      const data = await fetchJson("/api/daily-signal");
      setText(homeText, firstImpulseLine(data.impulse));
    }
    if (nextTitle || nextText) {
      const planning = await fetchJson("/api/planning");
      const action = planning?.planning?.next_action || {};
      const task = action.task || {};
      const slot = action.slot_hint || {};
      const slotText = slot.label ? `Slot: ${slot.label}` : "";
      setText(nextTitle, action.title || "Plan prüfen");
      setText(nextText, [action.reason, task.text ? `Aufgabe: ${task.text}` : "", slotText].filter(Boolean).join(" | "));
    }
  } catch (e) {
    setText(homeText, "Daily Signal gerade nicht verfuegbar.");
    setText(nextTitle, "Planung nicht verfügbar");
    setText(nextText, "Agata findet den nächsten Schritt gerade nicht.");
    console.error("[HOMARA] daily_signal home load failed", e);
  }

  document.querySelectorAll("[data-planning-action]").forEach((btn) => {
    if (btn.dataset.boundPlanningAction === "1") return;
    btn.dataset.boundPlanningAction = "1";
    btn.addEventListener("click", async (event) => {
      event.preventDefault();
      event.stopPropagation();
      const action = btn.dataset.planningAction || "";
      try {
        setText(nextStatus, "Agata bereitet das vor...");
        const data = await fetchJson("/api/planning/action", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action })
        });
        setText(nextStatus, data.message || "Erledigt.");
        if (action === "reschedule" || action === "split" || action === "schedule") {
          window.dispatchEvent(new CustomEvent("homara:todos-changed"));
        }
      } catch (e) {
        setText(nextStatus, e.message || "Aktion fehlgeschlagen.");
      }
    });
  });
}

function buildSeg(segEl, key, state) {
  // segEl: container, buttons 0..3
  segEl.innerHTML = "";
  for (let v = 0; v <= 3; v++) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "seg-btn";
    b.dataset.value = String(v);
    b.textContent = String(v);
    b.addEventListener("click", () => {
      state[key] = v;
      updateSeg(segEl, key, state);
    });
    segEl.appendChild(b);
  }
  updateSeg(segEl, key, state);
}

function updateSeg(segEl, key, state) {
  const cur = state[key] ?? 0;
  segEl.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.value) === cur);
  });
}

async function fetchJson(url, opts) {
  const r = await fetch(url, { cache: "no-store", ...opts });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const msg = data?.error || `HTTP ${r.status}`;
    throw new Error(msg);
  }
  return data;
}

export function initDailySignal() {
  renderHomeSignal();

  // Guard: Modul nur aktivieren, wenn Kachel existiert
  const root = $("#dailySignalCard");
  if (!root) return;

  // Elements
  const elToday = $("#idxToday", root);
  const el7d = $("#idx7d", root);
  const el30d = $("#idx30d", root);
  const elReact = $("#react14d", root);
  const elImpulse = $("#signalImpulse", root);
  const elSave = $("#saveDailyLog", root);
  const elStatus = $("#saveStatus", root);
  const elEngpass = $("#engpass", root);
  const overviewEls = {
    todayCount: $("#signalTodayCount", root),
    todayList: $("#signalTodayList", root),
    projectCount: $("#signalProjectCount", root),
    projectList: $("#signalProjectList", root),
    nextCount: $("#signalNextCount", root),
    nextList: $("#signalNextList", root)
  };

  const segEls = root.querySelectorAll(".seg[data-key]");

  const state = {
    day: null,
    projekt: 0,
    kreativ: 0,
    koerper: 0,
    operativ: 0,
    reaktiv: 0,
    engpass: ""
  };

  // Build segmented buttons
  segEls.forEach((segEl) => {
    const key = segEl.dataset.key;
    if (!key) return;
    buildSeg(segEl, key, state);
  });

  async function loadSignal() {
    try {
      setText(elImpulse, "Lade…");
      const data = await fetchJson("/api/daily-signal");

      const m = data.metrics || {};
      state.day = m.day || null;

      setText(elToday, fmtIdx(m.index_today));
      setText(el7d, fmtIdx(m.index_7d));
      setText(el30d, fmtIdx(m.index_30d));
      setText(elReact, fmtPct(m.reactive_ratio_14d));

      const imp = data.impulse
        ? `⚡ Impuls:\n${data.impulse}`
        : "Kein Impuls. System wirkt stabil.";

      setText(elImpulse, imp);
      renderDailyOverview(data, overviewEls);
    } catch (e) {
      setText(elImpulse, "Fehler beim Laden des Daily Signal.");
      console.error("[HOMARA] daily_signal load failed", e);
    }
  }

  async function saveLog() {
    try {
      setText(elStatus, "Speichere…");

      const payload = {
        day: state.day, // Server nimmt heute, falls null
        projekt: clamp03(state.projekt),
        kreativ: clamp03(state.kreativ),
        koerper: clamp03(state.koerper),
        operativ: clamp03(state.operativ),
        reaktiv: clamp03(state.reaktiv),
        engpass: (elEngpass?.value || "").trim() || null
      };

      const res = await fetchJson("/api/daily-log", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });

      if (!res.ok && res.ok !== undefined) {
        throw new Error(res.error || "Save failed");
      }

      setText(elStatus, "Gespeichert ✓");
      await loadSignal();
      window.setTimeout(() => setText(elStatus, ""), 2200);
    } catch (e) {
      setText(elStatus, "Speichern fehlgeschlagen.");
      console.error("[HOMARA] daily_signal save failed", e);
    }
  }

  if (elSave) elSave.addEventListener("click", saveLog);

  // Optional: Enter im Engpass Dropdown speichert nicht, aber wir könnten auto-save machen
  // elEngpass?.addEventListener("change", saveLog);

  // Initial load
  loadSignal();
}
