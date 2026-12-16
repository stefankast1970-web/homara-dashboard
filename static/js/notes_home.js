const NOTES_URL = "/api/note-pages";
const QUICK_URL = "/api/note-pages/quick";

let inited = false;
let notes = [];
let notebooks = [];
let inboxId = null;

const el = (id) => document.getElementById(id);

function setStatus(text) {
  const node = el("notesStatus");
  if (node) node.textContent = text || "";
}

function escapeHtml(value) {
  return String(value || "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

function compactText(value, maxLength = 130) {
  const clean = String(value || "").replace(/\s+/g, " ").trim();
  if (clean.length <= maxLength) return clean;
  return `${clean.slice(0, maxLength - 3).trimEnd()}...`;
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat("de-DE", { day: "2-digit", month: "2-digit", year: "2-digit" }).format(date);
}

async function fetchJson(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function renderNotebookTargets() {
  const select = el("notesTargetBook");
  if (!select) return;
  const previousValue = Number(select.value || 0);
  select.innerHTML = notebooks.map((notebook) => `
    <option value="${notebook.id}">${escapeHtml(notebook.name)}</option>
  `).join("");
  const selectedId = notebooks.some((notebook) => Number(notebook.id) === previousValue) ? previousValue : inboxId;
  if (selectedId) select.value = String(selectedId);
}

function renderPreview() {
  const preview = el("notesPreview");
  if (!preview) return;
  const needle = (el("notesSearch")?.value || "").trim().toLowerCase();
  const filtered = needle
    ? notes.filter((note) => `${note.title} ${note.preview} ${note.notebook_name}`.toLowerCase().includes(needle))
    : notes;
  const visible = filtered.slice(0, 6);

  if (!visible.length) {
    preview.innerHTML = `<div class="notes-empty">${needle ? "Nichts gefunden." : "Noch keine Notizen."}</div>`;
    return;
  }

  preview.innerHTML = visible.map((note) => `
    <a class="notes-preview-item" href="/notes?note=${note.id}">
      <div class="notes-preview-date">${escapeHtml(note.notebook_name || "Notiz")} · ${escapeHtml(formatDate(note.updated_at))}</div>
      <div class="notes-preview-text"><strong>${escapeHtml(note.title || "Neue Notiz")}</strong>${note.preview ? ` — ${escapeHtml(compactText(note.preview))}` : ""}</div>
    </a>
  `).join("");
}

async function loadNotes() {
  try {
    const booksData = await fetchJson("/api/notebooks");
    notebooks = Array.isArray(booksData.notebooks) ? booksData.notebooks : [];
    inboxId = notebooks.find((notebook) => String(notebook.name).toLowerCase() === "eingang")?.id || notebooks[0]?.id || null;
    renderNotebookTargets();
    const params = new URLSearchParams({ limit: "60" });
    if (inboxId) params.set("notebook_id", String(inboxId));
    const data = await fetchJson(`${NOTES_URL}?${params}`);
    notes = Array.isArray(data.notes) ? data.notes : [];
    const count = el("notesCount");
    if (count) count.textContent = String(notes.length);
    renderPreview();
  } catch (error) {
    setStatus(error.message || "Nicht geladen");
  }
}

async function addQuickNote() {
  const quick = el("notesQuickText");
  const text = quick?.value.trim() || "";
  if (!text) {
    quick?.focus();
    return;
  }

  setStatus("Speichere...");
  try {
    const targetId = Number(el("notesTargetBook")?.value || inboxId || 0) || null;
    const targetBook = notebooks.find((notebook) => Number(notebook.id) === Number(targetId));
    await fetchJson(QUICK_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, notebook_id: targetId }),
    });
    quick.value = "";
    setStatus(`In ${targetBook?.name || "Eingang"} gespeichert`);
    await loadNotes();
  } catch (error) {
    setStatus(error.message || "Fehler");
  }
  window.setTimeout(() => setStatus(""), 1800);
  quick?.focus();
}

function wireUp() {
  el("notesAddBtn")?.addEventListener("click", addQuickNote);
  el("notesSearch")?.addEventListener("input", renderPreview);
  el("notesQuickText")?.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      addQuickNote();
    }
  });
  window.addEventListener("pageshow", () => {
    loadNotes();
    window.setTimeout(loadNotes, 350);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") loadNotes();
  });
}

export function initNotes() {
  if (!el("notesQuickText") || !el("notesAddBtn") || inited) return;
  inited = true;
  wireUp();
  loadNotes();
}

if (localStorage.getItem("homara_debug") === "1") {
  window.homara = window.homara || {};
  window.homara.notes = { loadNotes, renderPreview };
}
