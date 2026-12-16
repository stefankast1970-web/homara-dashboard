import { initUiCore } from "./ui_core.js";
import { initThemeAuto } from "./theme_auto.js";

let notebooks = [];
let notes = [];
let subcategories = [];
let selectedNotebookId = null;
let selectedSubcategory = "";
let selectedNote = null;
let showArchived = false;
let showTrash = false;
let saveTimer = null;
let searchTimer = null;
let loadSequence = 0;
let attachmentSequence = 0;
let attachments = [];
let savedEditorRange = null;

const MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024;
const ALLOWED_ATTACHMENT_EXTENSIONS = new Set([
  "jpg", "jpeg", "png", "webp", "heic", "heif",
  "pdf", "txt", "md", "csv", "docx", "xlsx", "pptx",
]);
const NOTEBOOK_FALLBACK_COLORS = [
  "#d9783f", "#4f7cac", "#5f8f65", "#7b68a6",
  "#b85c5c", "#c49a38", "#3f8f8b", "#77808c",
];

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function notebookColor(notebook) {
  const stored = String(notebook?.color || "").trim().toLowerCase();
  if (/^#[0-9a-f]{6}$/.test(stored)) return stored;
  const id = Math.max(1, Number(notebook?.id) || 1);
  return NOTEBOOK_FALLBACK_COLORS[(id - 1) % NOTEBOOK_FALLBACK_COLORS.length];
}

function syncNotebookAccent() {
  const notebookId = selectedNotebookId ?? selectedNote?.notebook_id;
  const notebook = notebooks.find((item) => Number(item.id) === Number(notebookId));
  const color = notebook ? notebookColor(notebook) : NOTEBOOK_FALLBACK_COLORS[0];
  const page = document.querySelector(".notebook-page");
  page?.style.setProperty("--active-book-color", color);
  page?.style.setProperty("--notebook-accent", color);
}

async function fetchJson(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function setSaveStatus(text) {
  const node = $("#noteSaveStatus");
  if (node) node.textContent = text || "";
}

function setAttachmentStatus(text) {
  const node = $("#noteAttachmentStatus");
  if (node) node.textContent = text || "";
}

function formatBytes(value) {
  const bytes = Number(value || 0);
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(".0", "")} MB`;
}

function attachmentTypeLabel(attachment) {
  const extension = String(attachment.original_name || "").split(".").pop()?.toUpperCase();
  return extension && extension.length <= 5 ? extension : "DATEI";
}

function renderAttachments() {
  const grid = $("#noteAttachmentGrid");
  if (!grid) return;
  if (!attachments.length) {
    grid.innerHTML = '<div class="note-attachment-empty">Noch keine Anhaenge.</div>';
    return;
  }

  grid.innerHTML = attachments.map((attachment) => {
    const preview = attachment.preview_kind === "image"
      ? `<img src="${escapeHtml(attachment.preview_url)}" alt="" loading="lazy">`
      : `<span class="note-attachment-filemark">${escapeHtml(attachmentTypeLabel(attachment))}</span>`;
    const openUrl = attachment.preview_url || attachment.download_url;
    const target = ' target="_blank" rel="noopener"';
    return `
      <article class="note-attachment-card" data-attachment-id="${attachment.id}">
        <a class="note-attachment-preview" href="${escapeHtml(openUrl)}"${target}>
          ${preview}
        </a>
        <div class="note-attachment-copy">
          <strong title="${escapeHtml(attachment.original_name)}">${escapeHtml(attachment.original_name)}</strong>
          <span>${escapeHtml(formatBytes(attachment.size_bytes))}</span>
        </div>
        <div class="note-attachment-card-actions">
          <a href="${escapeHtml(attachment.download_url)}">Laden</a>
          <button type="button" data-action="delete-attachment" aria-label="${escapeHtml(attachment.original_name)} loeschen">Loeschen</button>
        </div>
      </article>
    `;
  }).join("");
}

async function loadAttachments(noteId) {
  const sequence = ++attachmentSequence;
  try {
    const data = await fetchJson(`/api/note-pages/${noteId}/attachments`);
    if (sequence !== attachmentSequence || Number(selectedNote?.id) !== Number(noteId)) return;
    attachments = Array.isArray(data.attachments) ? data.attachments : [];
    renderAttachments();
  } catch (error) {
    if (sequence === attachmentSequence) setAttachmentStatus(error.message);
  }
}

function formatUpdated(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `Bearbeitet ${new Intl.DateTimeFormat("de-DE", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date)}`;
}

function updateNoteUrl(noteId = null) {
  const url = new URL(window.location.href);
  if (noteId) url.searchParams.set("note", String(noteId));
  else url.searchParams.delete("note");
  window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
}

function showEmptyEditor() {
  attachmentSequence += 1;
  attachments = [];
  selectedNote = null;
  const form = $("#noteEditorForm");
  if (form) form.hidden = true;
  $("#noteEditorEmpty")?.removeAttribute("hidden");
  setSaveStatus("");
  setAttachmentStatus("");
  renderAttachments();
  updateNoteUrl();
  renderNotes();
  syncNotebookAccent();
}

function renderNotebooks() {
  const list = $("#notebookList");
  if (!list) return;

  list.innerHTML = notebooks.map((notebook) => `
    <div class="notebook-nav-row ${Number(selectedNotebookId) === Number(notebook.id) ? "is-active" : ""}" style="--book-color:${notebookColor(notebook)}">
      <button class="notebook-nav-item" type="button" data-notebook-id="${notebook.id}">
        <span>${escapeHtml(notebook.name)}</span>
        <em>${Number(notebook.note_count || 0)}</em>
      </button>
      <button class="notebook-rename-button" type="button" data-notebook-rename-id="${notebook.id}" title="${escapeHtml(notebook.name)} umbenennen" aria-label="${escapeHtml(notebook.name)} umbenennen">&#9998;</button>
      <label class="notebook-color-control" title="Farbe von ${escapeHtml(notebook.name)} aendern">
        <span class="sr-only">Farbe von ${escapeHtml(notebook.name)} aendern</span>
        <input type="color" value="${notebookColor(notebook)}" data-notebook-color-id="${notebook.id}">
      </label>
    </div>
  `).join("");

  const select = $("#noteNotebookSelect");
  if (select) {
    select.innerHTML = notebooks.map((notebook) => `
      <option value="${notebook.id}">${escapeHtml(notebook.name)}</option>
    `).join("");
    if (selectedNote) select.value = String(selectedNote.notebook_id);
  }
  syncNotebookAccent();
}

function renderNotes() {
  const list = $("#notePageList");
  if (!list) return;
  const selectedBook = notebooks.find((item) => Number(item.id) === Number(selectedNotebookId));
  const title = $("#noteListTitle");
  if (title) title.textContent = showTrash ? "Papierkorb" : (selectedSubcategory || selectedBook?.name || "Alle Notizen");

  if (!notes.length) {
    list.innerHTML = `<div class="notebook-list-empty">${showTrash ? "Der Papierkorb ist leer." : (showArchived ? "Das Archiv ist leer." : "Noch keine Notizen.")}</div>`;
    return;
  }

  list.innerHTML = notes.map((note) => `
    <button class="notebook-note-card ${Number(selectedNote?.id) === Number(note.id) ? "is-active" : ""}" type="button" data-note-id="${note.id}">
      <span class="notebook-note-card-head">
        <strong>${note.pinned ? '<span class="notebook-pin" aria-label="Angeheftet">&#9679;</span>' : ""}${escapeHtml(note.title || "Neue Notiz")}</strong>
        <time>${escapeHtml(formatUpdated(note.updated_at).replace("Bearbeitet ", ""))}</time>
      </span>
      <span class="notebook-note-preview">${escapeHtml(note.preview || "Leere Notiz")}</span>
      <span class="notebook-note-book">${escapeHtml(showTrash ? `Noch ${note.delete_days_left || 0} Tag${Number(note.delete_days_left) === 1 ? "" : "e"} wiederherstellbar` : [note.notebook_name, note.subcategory].filter(Boolean).join(" · "))}</span>
    </button>
  `).join("");
}

function showEditor(note) {
  selectedNote = note;
  syncNotebookAccent();
  $("#noteEditorEmpty")?.setAttribute("hidden", "");
  const form = $("#noteEditorForm");
  if (form) form.hidden = false;
  const title = $("#noteTitleInput");
  const content = $("#noteContentInput");
  const select = $("#noteNotebookSelect");
  const isDeleted = Boolean(note.deleted);
  if (title) title.value = note.title || "";
  if (title) title.disabled = isDeleted;
  if (content) {
    if (note.content_format === "rich") content.innerHTML = note.content || "";
    else content.textContent = note.content || "";
  }
  if (content) content.contentEditable = isDeleted ? "false" : "true";
  if (select) select.value = String(note.notebook_id);
  if (select) select.disabled = isDeleted;
  const subcategory = $("#noteSubcategoryInput");
  if (subcategory) subcategory.value = note.subcategory || "";
  if (subcategory) subcategory.disabled = isDeleted;
  const pin = $("#notePinBtn");
  if (pin) pin.hidden = isDeleted;
  pin?.setAttribute("aria-pressed", note.pinned ? "true" : "false");
  if (pin) pin.textContent = note.pinned ? "Losheften" : "Anheften";
  const archive = $("#noteArchiveBtn");
  if (archive) archive.hidden = isDeleted;
  if (archive) archive.textContent = note.archived ? "Wiederherstellen" : "Archivieren";
  const deleteButton = $("#noteDeleteBtn");
  if (deleteButton) deleteButton.textContent = isDeleted ? "Wiederherstellen" : "Loeschen";
  const updated = $("#noteUpdatedLabel");
  if (updated) updated.textContent = formatUpdated(note.updated_at);
  setSaveStatus("");
  setAttachmentStatus("");
  updateNoteUrl(note.id);
  renderNotes();
  loadAttachments(note.id);
}

async function loadNotebooks() {
  const data = await fetchJson("/api/notebooks");
  notebooks = Array.isArray(data.notebooks) ? data.notebooks : [];
  renderNotebooks();
}

function renderSubcategories() {
  const filter = $("#noteSubcategoryFilter");
  if (filter) {
    filter.innerHTML = '<option value="">Alle Unterkategorien</option>' + subcategories.map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`).join("");
    filter.value = selectedSubcategory;
  }
  const options = $("#noteSubcategoryOptions");
  if (options) options.innerHTML = subcategories.map((item) => `<option value="${escapeHtml(item)}"></option>`).join("");
  const search = $("#noteSearchInput");
  const selectedBook = notebooks.find((item) => Number(item.id) === Number(selectedNotebookId));
  if (search) search.placeholder = `In ${selectedBook?.name || "Notizen"} suchen`;
}

async function loadSubcategories() {
  const params = new URLSearchParams();
  if (selectedNotebookId !== null) params.set("notebook_id", String(selectedNotebookId));
  const data = await fetchJson(`/api/note-subcategories?${params}`);
  subcategories = Array.isArray(data.subcategories) ? data.subcategories : [];
  if (selectedSubcategory && !subcategories.includes(selectedSubcategory)) selectedSubcategory = "";
  renderSubcategories();
}

async function loadNotes({ keepSelection = true } = {}) {
  const sequence = ++loadSequence;
  const params = new URLSearchParams();
  if (selectedNotebookId !== null) params.set("notebook_id", String(selectedNotebookId));
  const query = $("#noteSearchInput")?.value.trim() || "";
  if (query) params.set("q", query);
  if (selectedSubcategory) params.set("subcategory", selectedSubcategory);
  if (showArchived) params.set("archived", "1");
  if (showTrash) params.set("trash", "1");
  const data = await fetchJson(`/api/note-pages?${params}`);
  if (sequence !== loadSequence) return;
  notes = Array.isArray(data.notes) ? data.notes : [];
  if (keepSelection && selectedNote && notes.some((note) => Number(note.id) === Number(selectedNote.id))) {
    // Keep the open editor while its list entry is refreshed.
  } else {
    selectedNote = null;
  }
  renderNotes();
  if (!selectedNote) showEmptyEditor();
}

async function selectAvailableNote(preferredId = null) {
  const target = notes.find((note) => Number(note.id) === Number(preferredId)) || notes[0];
  if (target) await selectNote(target.id);
  else showEmptyEditor();
}

async function selectNote(noteId) {
  if (saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = null;
    await saveCurrentNote();
  }
  const data = await fetchJson(`/api/note-pages/${noteId}`);
  showEditor(data.note);
  if (window.innerWidth <= 760) $("#noteEditor")?.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function createNote() {
  let notebookId = selectedNotebookId;
  if (notebookId === null) notebookId = notebooks[0]?.id;
  if (!notebookId) return;
  setSaveStatus("Lege an...");
  try {
    const data = await fetchJson("/api/note-pages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notebook_id: notebookId, title: "Neue Notiz", content: "", subcategory: selectedSubcategory }),
    });
    await Promise.all([loadNotebooks(), loadSubcategories(), loadNotes()]);
    showEditor(data.note);
    $("#noteTitleInput")?.select();
  } catch (error) {
    setSaveStatus(error.message);
  }
}

async function saveCurrentNote(extra = {}) {
  if (!selectedNote) return;
  const payload = {
    title: $("#noteTitleInput")?.value || "",
    content: currentEditorContent(),
    content_format: "rich",
    notebook_id: Number($("#noteNotebookSelect")?.value || selectedNote.notebook_id),
    subcategory: $("#noteSubcategoryInput")?.value.trim() || "",
    pinned: selectedNote.pinned,
    archived: selectedNote.archived,
    ...extra,
  };
  setSaveStatus("Speichere...");
  try {
    const data = await fetchJson(`/api/note-pages/${selectedNote.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    selectedNote = data.note;
    const updated = $("#noteUpdatedLabel");
    if (updated) updated.textContent = formatUpdated(selectedNote.updated_at);
    setSaveStatus("Gespeichert");
    await Promise.all([loadNotebooks(), loadSubcategories(), loadNotes()]);
    window.setTimeout(() => setSaveStatus(""), 1300);
  } catch (error) {
    setSaveStatus(error.message);
  }
}

function currentNotePayload() {
  if (!selectedNote) return null;
  return {
    title: $("#noteTitleInput")?.value || "",
    content: currentEditorContent(),
    content_format: "rich",
    notebook_id: Number($("#noteNotebookSelect")?.value || selectedNote.notebook_id),
    subcategory: $("#noteSubcategoryInput")?.value.trim() || "",
    pinned: selectedNote.pinned,
    archived: selectedNote.archived,
  };
}

function currentEditorContent() {
  const editor = $("#noteContentInput");
  if (!editor || !editor.innerText.trim()) return "";
  return editor.innerHTML;
}

function rememberEditorSelection() {
  const editor = $("#noteContentInput");
  const selection = window.getSelection();
  if (!editor || !selection?.rangeCount) return;
  const range = selection.getRangeAt(0);
  if (editor.contains(range.commonAncestorContainer)) savedEditorRange = range.cloneRange();
}

function restoreEditorSelection() {
  const editor = $("#noteContentInput");
  if (!editor) return;
  editor.focus();
  if (!savedEditorRange) return;
  const selection = window.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(savedEditorRange);
}

function applyEditorCommand(command, value = null) {
  restoreEditorSelection();
  document.execCommand(command, false, value);
  rememberEditorSelection();
  queueSave();
}

function savePendingNoteOnPageHide() {
  if (!saveTimer || !selectedNote) return;
  clearTimeout(saveTimer);
  saveTimer = null;
  const payload = currentNotePayload();
  if (!payload) return;
  const body = new Blob([JSON.stringify(payload)], { type: "application/json" });
  navigator.sendBeacon(`/api/note-pages/${selectedNote.id}/autosave`, body);
}

function queueSave() {
  setSaveStatus("Ungespeichert");
  if (saveTimer) clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    saveTimer = null;
    saveCurrentNote();
  }, 650);
}

async function flushPendingSave() {
  if (!saveTimer) return;
  clearTimeout(saveTimer);
  saveTimer = null;
  await saveCurrentNote();
}

function validateAttachment(file) {
  const extension = String(file?.name || "").split(".").pop()?.toLowerCase() || "";
  if (!ALLOWED_ATTACHMENT_EXTENSIONS.has(extension)) {
    throw new Error(`${file.name || "Datei"}: Dateityp nicht unterstuetzt`);
  }
  if (!file.size) throw new Error(`${file.name || "Datei"}: Datei ist leer`);
  if (file.size > MAX_ATTACHMENT_BYTES) {
    throw new Error(`${file.name}: groesser als 25 MB`);
  }
}

async function uploadAttachments(fileList) {
  if (!selectedNote) return;
  const files = [...(fileList || [])];
  if (!files.length) return;
  const noteId = selectedNote.id;
  try {
    files.forEach(validateAttachment);
    for (let index = 0; index < files.length; index += 1) {
      const file = files[index];
      setAttachmentStatus(`Lade ${index + 1} von ${files.length}: ${file.name}`);
      const formData = new FormData();
      formData.append("file", file, file.name);
      await fetchJson(`/api/note-pages/${noteId}/attachments`, {
        method: "POST",
        body: formData,
      });
    }
    if (Number(selectedNote?.id) === Number(noteId)) {
      await loadAttachments(noteId);
      setAttachmentStatus(files.length === 1 ? "Anhang gespeichert" : `${files.length} Anhaenge gespeichert`);
      window.setTimeout(() => setAttachmentStatus(""), 1800);
    }
  } catch (error) {
    setAttachmentStatus(error.message);
  } finally {
    const cameraInput = $("#noteCameraInput");
    const fileInput = $("#noteFileInput");
    if (cameraInput) cameraInput.value = "";
    if (fileInput) fileInput.value = "";
  }
}

async function deleteAttachment(attachmentId) {
  const attachment = attachments.find((item) => Number(item.id) === Number(attachmentId));
  if (!attachment || !selectedNote) return;
  if (!window.confirm(`Anhang „${attachment.original_name}“ endgueltig loeschen?`)) return;
  const noteId = selectedNote.id;
  setAttachmentStatus("Loesche Anhang...");
  try {
    await fetchJson(`/api/note-attachments/${attachment.id}`, { method: "DELETE" });
    if (Number(selectedNote?.id) === Number(noteId)) {
      await loadAttachments(noteId);
      setAttachmentStatus("Anhang geloescht");
      window.setTimeout(() => setAttachmentStatus(""), 1400);
    }
  } catch (error) {
    setAttachmentStatus(error.message);
  }
}

async function addNotebook(event) {
  event.preventDefault();
  const input = $("#notebookNameInput");
  const name = input?.value.trim() || "";
  const color = $("#notebookColorInput")?.value || NOTEBOOK_FALLBACK_COLORS[0];
  if (!name) return;
  try {
    const data = await fetchJson("/api/notebooks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, color }),
    });
    if (input) input.value = "";
    selectedNotebookId = data.notebook.id;
    await Promise.all([loadNotebooks(), loadSubcategories(), loadNotes({ keepSelection: false })]);
  } catch (error) {
    setSaveStatus(error.message);
  }
}

async function changeNotebookColor(input) {
  const notebook = notebooks.find((item) => Number(item.id) === Number(input.dataset.notebookColorId));
  if (!notebook) return;
  const previousColor = notebookColor(notebook);
  try {
    const data = await fetchJson(`/api/notebooks/${notebook.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: notebook.name, color: input.value }),
    });
    notebook.color = data.notebook.color;
    renderNotebooks();
    setSaveStatus("Farbe gespeichert");
  } catch (error) {
    input.value = previousColor;
    setSaveStatus(error.message);
  }
}

async function renameNotebook(notebookId) {
  const notebook = notebooks.find((item) => Number(item.id) === Number(notebookId));
  if (!notebook) return;
  const name = window.prompt("Neuer Name des Notizbuchs:", notebook.name)?.trim() || "";
  if (!name || name === notebook.name) return;
  try {
    const data = await fetchJson(`/api/notebooks/${notebook.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, color: notebookColor(notebook) }),
    });
    if (selectedNote && Number(selectedNote.notebook_id) === Number(notebook.id)) {
      selectedNote.notebook_name = data.notebook.name;
    }
    await Promise.all([loadNotebooks(), loadNotes({ keepSelection: true })]);
    renderNotebooks();
    renderNotes();
    setSaveStatus("Notizbuch umbenannt");
    window.setTimeout(() => setSaveStatus(""), 1400);
  } catch (error) {
    setSaveStatus(error.message);
  }
}

async function deleteCurrentNote() {
  if (!selectedNote) return;
  const title = selectedNote.title || "Neue Notiz";
  if (selectedNote.deleted) {
    try {
      const data = await fetchJson(`/api/note-pages/${selectedNote.id}/restore`, { method: "POST" });
      showEmptyEditor();
      await Promise.all([loadNotebooks(), loadNotes({ keepSelection: false })]);
      setSaveStatus(`„${data.note.title}“ wurde wiederhergestellt.`);
    } catch (error) {
      setSaveStatus(error.message);
    }
    return;
  }
  if (!window.confirm(`Notiz „${title}“ in den Papierkorb verschieben?\n\nSie kann sieben Tage lang wiederhergestellt werden.`)) return;
  if (saveTimer) {
    clearTimeout(saveTimer);
    saveTimer = null;
  }
  const noteId = selectedNote.id;
  const currentIndex = notes.findIndex((note) => Number(note.id) === Number(noteId));
  const preferredNextId = notes[currentIndex + 1]?.id || notes[currentIndex - 1]?.id || null;
  setSaveStatus("Loesche...");
  try {
    await fetchJson(`/api/note-pages/${noteId}`, { method: "DELETE" });
    showEmptyEditor();
    await Promise.all([loadNotebooks(), loadNotes({ keepSelection: false })]);
    await selectAvailableNote(preferredNextId);
    setSaveStatus("Notiz liegt sieben Tage im Papierkorb.");
  } catch (error) {
    setSaveStatus(error.message);
  }
}

function wireEvents() {
  $(".notebook-top .back-link")?.addEventListener("click", async (event) => {
    if (!saveTimer) return;
    event.preventDefault();
    const href = event.currentTarget.href;
    await flushPendingSave();
    window.location.href = href;
  });
  $("#notebookList")?.addEventListener("click", async (event) => {
    const renameButton = event.target.closest("[data-notebook-rename-id]");
    if (renameButton) {
      await renameNotebook(Number(renameButton.dataset.notebookRenameId));
      return;
    }
    const button = event.target.closest("[data-notebook-id]");
    if (!button) return;
    await flushPendingSave();
    selectedNotebookId = Number(button.dataset.notebookId);
    selectedSubcategory = "";
    showEmptyEditor();
    await Promise.all([loadSubcategories(), loadNotes({ keepSelection: false })]);
    renderNotebooks();
  });
  $("#notebookList")?.addEventListener("change", (event) => {
    const input = event.target.closest("[data-notebook-color-id]");
    if (input) changeNotebookColor(input);
  });
  $("#notePageList")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-note-id]");
    if (button) selectNote(Number(button.dataset.noteId));
  });
  $("#notebookAddForm")?.addEventListener("submit", addNotebook);
  $("#noteCreateBtn")?.addEventListener("click", createNote);
  $("#noteTitleInput")?.addEventListener("input", queueSave);
  $("#noteContentInput")?.addEventListener("input", queueSave);
  $("#noteSubcategoryInput")?.addEventListener("input", queueSave);
  $("#noteContentInput")?.addEventListener("keyup", rememberEditorSelection);
  $("#noteContentInput")?.addEventListener("mouseup", rememberEditorSelection);
  $("#noteContentInput")?.addEventListener("focus", rememberEditorSelection);
  $("#noteContentInput")?.addEventListener("paste", (event) => {
    event.preventDefault();
    document.execCommand("insertText", false, event.clipboardData?.getData("text/plain") || "");
  });
  $("#noteFormatToolbar")?.addEventListener("mousedown", (event) => {
    if (event.target.closest("button[data-note-command]")) event.preventDefault();
  });
  $("#noteFormatToolbar")?.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-note-command]");
    if (button) applyEditorCommand(button.dataset.noteCommand);
  });
  $("#noteBlockFormat")?.addEventListener("pointerdown", rememberEditorSelection);
  $("#noteBlockFormat")?.addEventListener("change", (event) => {
    applyEditorCommand("formatBlock", event.target.value);
    event.target.value = "p";
  });
  $("#noteNotebookSelect")?.addEventListener("change", () => saveCurrentNote());
  $("#notePinBtn")?.addEventListener("click", async () => {
    if (!selectedNote) return;
    await saveCurrentNote({ pinned: !selectedNote.pinned });
    showEditor(selectedNote);
  });
  $("#noteArchiveBtn")?.addEventListener("click", async () => {
    if (!selectedNote) return;
    const currentIndex = notes.findIndex((note) => Number(note.id) === Number(selectedNote.id));
    const preferredNextId = notes[currentIndex + 1]?.id || notes[currentIndex - 1]?.id || null;
    await saveCurrentNote({ archived: !selectedNote.archived });
    showEmptyEditor();
    await loadNotes({ keepSelection: false });
    await selectAvailableNote(preferredNextId);
  });
  $("#noteDeleteBtn")?.addEventListener("click", deleteCurrentNote);
  $("#noteCameraBtn")?.addEventListener("click", () => $("#noteCameraInput")?.click());
  $("#noteFileBtn")?.addEventListener("click", () => $("#noteFileInput")?.click());
  $("#noteCameraInput")?.addEventListener("change", (event) => uploadAttachments(event.target.files));
  $("#noteFileInput")?.addEventListener("change", (event) => uploadAttachments(event.target.files));
  $("#noteAttachmentGrid")?.addEventListener("click", (event) => {
    const button = event.target.closest('[data-action="delete-attachment"]');
    const card = button?.closest("[data-attachment-id]");
    if (card) deleteAttachment(Number(card.dataset.attachmentId));
  });
  const dropzone = $("#noteAttachmentDropzone");
  ["dragenter", "dragover"].forEach((eventName) => {
    dropzone?.addEventListener(eventName, (event) => {
      event.preventDefault();
      dropzone.classList.add("is-dragging");
    });
  });
  ["dragleave", "drop"].forEach((eventName) => {
    dropzone?.addEventListener(eventName, (event) => {
      event.preventDefault();
      dropzone.classList.remove("is-dragging");
    });
  });
  dropzone?.addEventListener("drop", (event) => uploadAttachments(event.dataTransfer?.files));
  $("#noteArchiveFilter")?.addEventListener("click", async () => {
    await flushPendingSave();
    showArchived = !showArchived;
    showTrash = false;
    const button = $("#noteArchiveFilter");
    button?.setAttribute("aria-pressed", showArchived ? "true" : "false");
    button?.classList.toggle("is-active", showArchived);
    const trashButton = $("#noteTrashFilter");
    trashButton?.setAttribute("aria-pressed", "false");
    trashButton?.classList.remove("is-active");
    showEmptyEditor();
    await loadNotes({ keepSelection: false });
  });
  $("#noteTrashFilter")?.addEventListener("click", async () => {
    await flushPendingSave();
    showTrash = !showTrash;
    showArchived = false;
    const button = $("#noteTrashFilter");
    button?.setAttribute("aria-pressed", showTrash ? "true" : "false");
    button?.classList.toggle("is-active", showTrash);
    const archiveButton = $("#noteArchiveFilter");
    archiveButton?.setAttribute("aria-pressed", "false");
    archiveButton?.classList.remove("is-active");
    showEmptyEditor();
    await loadNotes({ keepSelection: false });
  });
  $("#noteSubcategoryFilter")?.addEventListener("change", async (event) => {
    await flushPendingSave();
    selectedSubcategory = event.target.value || "";
    showEmptyEditor();
    await loadNotes({ keepSelection: false });
  });
  $("#noteSearchInput")?.addEventListener("input", () => {
    if (searchTimer) clearTimeout(searchTimer);
    searchTimer = window.setTimeout(async () => {
      await flushPendingSave();
      await loadNotes({ keepSelection: true });
    }, 220);
  });
  window.addEventListener("pagehide", savePendingNoteOnPageHide);
  window.addEventListener("beforeunload", savePendingNoteOnPageHide);
}

async function init() {
  initUiCore();
  initThemeAuto();
  wireEvents();
  try {
    const requestedNoteId = Number(new URLSearchParams(window.location.search).get("note") || 0);
    await loadNotebooks();
    if (requestedNoteId) {
      const data = await fetchJson(`/api/note-pages/${requestedNoteId}`);
      selectedNotebookId = Number(data.note.notebook_id);
      await Promise.all([loadSubcategories(), loadNotes({ keepSelection: false })]);
      showEditor(data.note);
    } else {
      const inbox = notebooks.find((notebook) => String(notebook.name || "").trim().toLowerCase() === "eingang");
      selectedNotebookId = Number(inbox?.id || notebooks[0]?.id || 0) || null;
      await Promise.all([loadSubcategories(), loadNotes({ keepSelection: false })]);
      renderNotebooks();
    }
  } catch (error) {
    setSaveStatus(error.message);
  }
}

init();
