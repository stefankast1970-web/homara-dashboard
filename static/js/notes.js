const NOTES_URL = "/api/notes";

let _inited = false;
let _notesTimer = null;

const el = (id) => document.getElementById(id);
const elText = () => el("notesText");
const elQuickText = () => el("notesQuickText");
const elSaveBtn = () => el("notesSaveBtn");
const elAddBtn = () => el("notesAddBtn");
const elEditorBtn = () => el("notesEditorBtn");
const elCollapseBtn = () => el("notesCollapseBtn");
const elEditorPanel = () => el("notesEditorPanel");
const elSearch = () => el("notesSearch");
const elPreview = () => el("notesPreview");
const elCount = () => el("notesCount");
const elStatus = () => el("notesStatus");

function setStatus(text) {
  const node = elStatus();
  if (node) node.textContent = text || "";
}

function getNotesText() {
  return elText()?.value || "";
}

function setNotesText(text) {
  const ta = elText();
  if (ta) ta.value = text || "";
}

function todayStamp() {
  const d = new Date();
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}`;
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

function parseEntries(text) {
  const entries = [];
  let section = "Allgemein";
  let paragraph = [];

  const flushParagraph = () => {
    const clean = paragraph.join(" ").replace(/\s+/g, " ").trim();
    if (clean) entries.push({ section, text: clean });
    paragraph = [];
  };

  String(text || "").split(/\r?\n/).forEach((rawLine) => {
    const line = rawLine.trim();
    if (!line) {
      flushParagraph();
      return;
    }

    const heading = line.match(/^#{1,3}\s+(.+)$/);
    if (heading) {
      flushParagraph();
      section = heading[1].trim() || "Allgemein";
      return;
    }

    const bullet = line.match(/^[-*]\s+(.+)$/);
    if (bullet) {
      flushParagraph();
      entries.push({ section, text: bullet[1].trim() });
      return;
    }

    paragraph.push(line);
  });

  flushParagraph();
  return entries;
}

function renderPreview() {
  const preview = elPreview();
  if (!preview) return;

  const entries = parseEntries(getNotesText());
  const count = elCount();
  if (count) count.textContent = String(entries.length);

  const needle = (elSearch()?.value || "").trim().toLowerCase();
  const filtered = needle
    ? entries.filter((entry) => `${entry.section} ${entry.text}`.toLowerCase().includes(needle))
    : entries;
  const visible = filtered.slice(-6).reverse();

  if (!visible.length) {
    preview.innerHTML = `<div class="notes-empty">${needle ? "Nichts gefunden." : "Noch keine Notizen."}</div>`;
    return;
  }

  preview.innerHTML = visible.map((entry) => `
    <div class="notes-preview-item">
      <div class="notes-preview-date">${escapeHtml(entry.section)}</div>
      <div class="notes-preview-text">${escapeHtml(compactText(entry.text))}</div>
    </div>
  `).join("");
}

function appendEntry(current, noteText) {
  const heading = `## ${todayStamp()}`;
  const entry = `- ${String(noteText || "").replace(/\s+/g, " ").trim()}`;
  const base = String(current || "").trim();

  if (!base) return `${heading}\n${entry}`;
  if (base.includes(heading)) return `${base}\n${entry}`;
  return `${base}\n\n${heading}\n${entry}`;
}

function setEditorOpen(open) {
  const panel = elEditorPanel();
  const btn = elEditorBtn();
  if (!panel) return;

  panel.classList.toggle("hidden", !open);
  btn?.setAttribute("aria-expanded", open ? "true" : "false");

  if (open) {
    window.setTimeout(() => elText()?.focus(), 0);
  }
}

async function loadNotes() {
  const ta = elText();
  if (!ta) return;

  try {
    const r = await fetch(NOTES_URL, { cache: "no-store" });
    if (!r.ok) {
      setStatus("Nicht geladen");
      return;
    }

    const data = await r.json();
    setNotesText((data && data.text) ? data.text : "");
    renderPreview();
  } catch (_) {
    setStatus("Offline?");
  }
}

async function saveNotes() {
  const ta = elText();
  if (!ta) return;

  setStatus("Speichere...");
  try {
    const r = await fetch(NOTES_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: ta.value }),
    });

    setStatus(r.ok ? "Gespeichert" : "Fehler");
  } catch (_) {
    setStatus("Offline?");
  }

  window.setTimeout(() => setStatus(""), 1800);
}

function queueSave() {
  setStatus("Ungespeichert");
  if (_notesTimer) clearTimeout(_notesTimer);
  _notesTimer = window.setTimeout(saveNotes, 700);
}

async function addQuickNote() {
  const quick = elQuickText();
  const text = quick?.value.trim() || "";
  if (!text) {
    quick?.focus();
    return;
  }

  setNotesText(appendEntry(getNotesText(), text));
  quick.value = "";
  renderPreview();
  await saveNotes();
  quick.focus();
}

function wireUp() {
  const ta = elText();

  elSaveBtn()?.addEventListener("click", saveNotes);
  elAddBtn()?.addEventListener("click", addQuickNote);
  elEditorBtn()?.addEventListener("click", () => {
    const panel = elEditorPanel();
    setEditorOpen(panel?.classList.contains("hidden") ?? true);
  });
  elCollapseBtn()?.addEventListener("click", () => setEditorOpen(false));
  elSearch()?.addEventListener("input", renderPreview);

  elQuickText()?.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      addQuickNote();
    }
  });

  ta?.addEventListener("input", () => {
    renderPreview();
    queueSave();
  });
}

export function initNotes() {
  if (!elText() || !elSaveBtn()) return;
  if (_inited) return;
  _inited = true;

  wireUp();
  renderPreview();
  loadNotes();
}

if (localStorage.getItem("homara_debug") === "1") {
  window.homara = window.homara || {};
  window.homara.notes = { loadNotes, saveNotes, renderPreview };
}
