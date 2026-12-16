import { initUiCore } from "./ui_core.js";
import { initThemeAuto } from "./theme_auto.js";

const moneyFormatter = new Intl.NumberFormat("de-DE", {
  style: "currency",
  currency: "EUR",
});
const monthFormatter = new Intl.DateTimeFormat("de-DE", {
  month: "long",
  year: "numeric",
});
const dateFormatter = new Intl.DateTimeFormat("de-DE", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
});

const categoryLabels = {
  salary: "Gehalt",
  housing: "Wohnen",
  groceries: "Lebensmittel",
  mobility: "Mobilitaet",
  leisure: "Freizeit",
  health: "Gesundheit",
  household: "Haushalt",
  contracts: "Vertraege",
  other: "Sonstiges",
};

const accountTypeLabels = {
  checking: "Girokonto",
  cash: "Bargeld",
  savings: "Tagesgeld / Sparen",
  credit: "Kreditkarte",
  other: "Sonstiges",
};

let entries = [];
let accounts = [];
let editingEntryId = null;
let editingAccountId = null;

const $ = (selector) => document.querySelector(selector);

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, { cache: "no-store", ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function localIsoDate(date = new Date()) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

function currentMonth() {
  return localIsoDate().slice(0, 7);
}

function amountFromCents(cents) {
  return moneyFormatter.format(Number(cents || 0) / 100);
}

function setStatus(message, isError = false) {
  const status = $("#householdStatus");
  if (!status) return;
  status.textContent = message || "";
  status.classList.toggle("is-error", isError);
}

function setAccountStatus(message, isError = false) {
  const status = $("#householdAccountStatus");
  if (!status) return;
  status.textContent = message || "";
  status.classList.toggle("is-error", isError);
}

function selectedType() {
  return document.querySelector('input[name="householdType"]:checked')?.value || "expense";
}

function setSelectedType(type) {
  const input = document.querySelector(`input[name="householdType"][value="${type}"]`);
  if (input) input.checked = true;
}

function setDefaultCategory(type) {
  const select = $("#householdCategory");
  if (!select) return;
  if (type === "income" && select.value !== "salary" && select.value !== "other") {
    select.value = "salary";
  } else if (type === "expense" && select.value === "salary") {
    select.value = "groceries";
  }
}

function resetForm() {
  editingEntryId = null;
  $("#householdEntryForm")?.reset();
  setSelectedType("expense");
  $("#householdDate").value = localIsoDate();
  $("#householdCategory").value = "groceries";
  const firstAccount = accounts.find((account) => account.active);
  if (firstAccount) $("#householdAccount").value = String(firstAccount.id);
  $("#householdFormMode").textContent = "Neue Buchung";
  $("#householdSaveBtn").textContent = "Speichern";
  setStatus("");
}

function openEntryDialog() {
  const dialog = $("#householdEntryDialog");
  if (!dialog?.open) dialog?.showModal();
  window.setTimeout(() => $("#householdAmount")?.focus(), 40);
}

function closeEntryDialog() {
  $("#householdEntryDialog")?.close();
  resetForm();
}

function entryCard(entry) {
  const isIncome = entry.type === "income";
  const sign = isIncome ? "+" : "−";
  const bookedOn = new Date(`${entry.booked_on}T12:00:00`);
  return `
    <article class="household-entry ${isIncome ? "is-income" : "is-expense"}" data-id="${entry.id}">
      <div class="household-entry-date">
        <span>${escapeHtml(dateFormatter.format(bookedOn))}</span>
      </div>
      <div class="household-entry-copy">
        <strong>${escapeHtml(entry.description)}</strong>
        <span>${escapeHtml(entry.account_name || "Allgemein")} · ${escapeHtml(categoryLabels[entry.category] || "Sonstiges")}</span>
      </div>
      <div class="household-entry-amount">${sign}${escapeHtml(amountFromCents(entry.amount_cents))}</div>
      <div class="household-entry-actions">
        <button class="btn ghost" type="button" data-action="edit" aria-label="Buchung bearbeiten">Bearbeiten</button>
        <button class="btn ghost" type="button" data-action="delete" aria-label="Buchung loeschen">Loeschen</button>
      </div>
    </article>
  `;
}

function renderAccounts() {
  const activeAccounts = accounts.filter((account) => account.active);
  const filter = $("#householdAccountFilter");
  const previousFilter = filter?.value || "";
  if (filter) {
    filter.innerHTML = `<option value="">Alle Konten</option>${activeAccounts.map((account) => `<option value="${account.id}">${escapeHtml(account.name)}</option>`).join("")}`;
    filter.value = activeAccounts.some((account) => String(account.id) === previousFilter) ? previousFilter : "";
  }

  const bookingSelect = $("#householdAccount");
  const previousBooking = bookingSelect?.value || "";
  if (bookingSelect) {
    bookingSelect.innerHTML = activeAccounts.map((account) => `<option value="${account.id}">${escapeHtml(account.name)}</option>`).join("");
    bookingSelect.value = activeAccounts.some((account) => String(account.id) === previousBooking)
      ? previousBooking
      : String(activeAccounts[0]?.id || "");
  }

  const cards = $("#householdAccountList");
  if (cards) {
    cards.innerHTML = activeAccounts.length ? activeAccounts.map((account) => `
      <button class="household-account-chip" type="button" data-account-filter="${account.id}">
        <span>${escapeHtml(account.name)}</span>
        <small>${escapeHtml(accountTypeLabels[account.type] || "Sonstiges")}</small>
        <strong class="${Number(account.balance_cents || 0) < 0 ? "is-negative" : ""}">${escapeHtml(amountFromCents(account.balance_cents))}</strong>
      </button>
    `).join("") : '<div class="household-category-empty">Noch kein aktives Konto.</div>';
  }

  const manager = $("#householdAccountManagerList");
  if (manager) {
    manager.innerHTML = accounts.map((account) => `
      <article class="household-account-manager-row" data-account-id="${account.id}">
        <span><strong>${escapeHtml(account.name)}</strong><small>${escapeHtml(accountTypeLabels[account.type] || "Sonstiges")} · Start ${escapeHtml(amountFromCents(account.opening_balance_cents))}</small></span>
        <b class="${Number(account.balance_cents || 0) < 0 ? "is-negative" : ""}">${escapeHtml(amountFromCents(account.balance_cents))}</b>
        <button class="btn ghost" type="button" data-action="edit-account">Bearbeiten</button>
      </article>
    `).join("");
  }
}

async function loadAccounts() {
  const data = await fetchJson("/api/household-accounts");
  accounts = Array.isArray(data.accounts) ? data.accounts : [];
  renderAccounts();
}

function renderEntries() {
  const list = $("#householdEntryList");
  if (!list) return;
  list.innerHTML = entries.length
    ? entries.map(entryCard).join("")
    : `<div class="card household-empty">
        <span>Noch keine Buchungen</span>
        <strong>Dieser Monat ist noch ganz leer.</strong>
        <button class="btn primary" type="button" data-action="create">Erste Buchung eintragen</button>
      </div>`;
  $("#householdEntryCount").textContent = entries.length === 1 ? "1 Buchung" : `${entries.length} Buchungen`;
}

function renderCategoryBreakdown() {
  const totals = new Map();
  entries.filter((entry) => entry.type === "expense").forEach((entry) => {
    totals.set(entry.category, (totals.get(entry.category) || 0) + Number(entry.amount_cents || 0));
  });
  const categories = [...totals.entries()].sort((left, right) => right[1] - left[1]);
  const total = categories.reduce((sum, item) => sum + item[1], 0);
  const list = $("#householdCategoryList");
  const top = $("#householdTopCategory");
  if (!categories.length || total <= 0) {
    list.innerHTML = '<div class="household-category-empty">Sobald du Ausgaben einträgst, siehst du hier ihre Verteilung.</div>';
    top.textContent = "Noch keine Ausgaben";
    return;
  }
  const [topCategory] = categories[0];
  top.textContent = `Groesster Anteil: ${categoryLabels[topCategory] || "Sonstiges"}`;
  list.innerHTML = categories.map(([category, cents], index) => {
    const percentage = Math.max(2, Math.round((cents / total) * 100));
    return `<div class="household-category-row" style="--category-index:${index};--category-width:${percentage}%">
      <div class="household-category-copy">
        <strong>${escapeHtml(categoryLabels[category] || "Sonstiges")}</strong>
        <span>${escapeHtml(amountFromCents(cents))} · ${percentage}%</span>
      </div>
      <div class="household-category-track"><i></i></div>
    </div>`;
  }).join("");
}

function renderSummary(summary = {}) {
  $("#householdIncome").textContent = amountFromCents(summary.income_cents);
  $("#householdExpense").textContent = amountFromCents(summary.expense_cents);
  const balance = Number(summary.balance_cents || 0);
  $("#householdBalance").textContent = amountFromCents(balance);
  $("#householdBalance").classList.toggle("is-negative", balance < 0);

  const monthDate = new Date(`${$("#householdMonth").value}-01T12:00:00`);
  const monthLabel = monthFormatter.format(monthDate);
  $("#householdListTitle").textContent = monthLabel;
  $("#householdDashboardTitle").textContent = monthLabel;
}

async function loadMonth() {
  const month = $("#householdMonth").value || currentMonth();
  const accountId = $("#householdAccountFilter")?.value || "";
  const query = new URLSearchParams({ month });
  if (accountId) query.set("account_id", accountId);
  const data = await fetchJson(`/api/household-entries?${query.toString()}`);
  entries = Array.isArray(data.entries) ? data.entries : [];
  renderSummary(data.summary);
  renderCategoryBreakdown();
  renderEntries();
}

function formPayload() {
  return {
    type: selectedType(),
    amount: $("#householdAmount").value,
    booked_on: $("#householdDate").value,
    category: $("#householdCategory").value,
    account_id: $("#householdAccount").value,
    description: $("#householdDescription").value.trim(),
  };
}

async function saveEntry(event) {
  event.preventDefault();
  setStatus(editingEntryId ? "Aenderung wird gespeichert ..." : "Buchung wird gespeichert ...");
  try {
    const url = editingEntryId ? `/api/household-entries/${editingEntryId}` : "/api/household-entries";
    await fetchJson(url, {
      method: editingEntryId ? "PATCH" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(formPayload()),
    });
    const selectedMonth = $("#householdDate").value.slice(0, 7);
    $("#householdMonth").value = selectedMonth;
    resetForm();
    await loadMonth();
    await loadAccounts();
    $("#householdEntryDialog")?.close();
  } catch (error) {
    setStatus(error.message, true);
  }
}

function editEntry(entryId) {
  const entry = entries.find((item) => Number(item.id) === Number(entryId));
  if (!entry) return;
  editingEntryId = Number(entry.id);
  setSelectedType(entry.type);
  $("#householdAmount").value = (Number(entry.amount_cents) / 100).toFixed(2);
  $("#householdDate").value = entry.booked_on;
  $("#householdCategory").value = entry.category;
  $("#householdAccount").value = String(entry.account_id);
  $("#householdDescription").value = entry.description;
  $("#householdFormMode").textContent = "Buchung bearbeiten";
  $("#householdSaveBtn").textContent = "Aenderung speichern";
  setStatus("");
  openEntryDialog();
}

async function deleteEntry(entryId) {
  const entry = entries.find((item) => Number(item.id) === Number(entryId));
  if (!entry || !window.confirm(`„${entry.description}“ wirklich loeschen?`)) return;
  try {
    await fetchJson(`/api/household-entries/${entry.id}`, { method: "DELETE" });
    if (editingEntryId === Number(entry.id)) resetForm();
    await loadMonth();
    await loadAccounts();
  } catch (error) {
    setStatus(error.message, true);
  }
}

function stepMonth(offset) {
  const [year, month] = ($("#householdMonth").value || currentMonth()).split("-").map(Number);
  const target = new Date(year, month - 1 + offset, 1, 12);
  $("#householdMonth").value = `${target.getFullYear()}-${String(target.getMonth() + 1).padStart(2, "0")}`;
  loadMonth().catch((error) => setStatus(error.message, true));
}

function resetAccountForm() {
  editingAccountId = null;
  $("#householdAccountForm")?.reset();
  $("#householdAccountType").value = "checking";
  $("#householdAccountOpening").value = "0.00";
  $("#householdAccountFormMode").textContent = "Neues Konto";
  $("#householdAccountSave").textContent = "Konto anlegen";
  setAccountStatus("");
}

function openAccountDialog() {
  renderAccounts();
  const dialog = $("#householdAccountDialog");
  if (!dialog?.open) dialog?.showModal();
}

function closeAccountDialog() {
  $("#householdAccountDialog")?.close();
  resetAccountForm();
}

function editAccount(accountId) {
  const account = accounts.find((item) => Number(item.id) === Number(accountId));
  if (!account) return;
  editingAccountId = Number(account.id);
  $("#householdAccountName").value = account.name;
  $("#householdAccountType").value = account.type;
  $("#householdAccountOpening").value = (Number(account.opening_balance_cents || 0) / 100).toFixed(2);
  $("#householdAccountFormMode").textContent = "Konto bearbeiten";
  $("#householdAccountSave").textContent = "Aenderung speichern";
  setAccountStatus("");
}

async function saveAccount(event) {
  event.preventDefault();
  setAccountStatus(editingAccountId ? "Aenderung wird gespeichert ..." : "Konto wird angelegt ...");
  try {
    const url = editingAccountId ? `/api/household-accounts/${editingAccountId}` : "/api/household-accounts";
    await fetchJson(url, {
      method: editingAccountId ? "PATCH" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: $("#householdAccountName").value.trim(),
        type: $("#householdAccountType").value,
        opening_balance: $("#householdAccountOpening").value,
      }),
    });
    resetAccountForm();
    await loadAccounts();
    await loadMonth();
  } catch (error) {
    setAccountStatus(error.message, true);
  }
}

async function initHousehold() {
  $("#householdMonth").value = currentMonth();
  $("#householdDate").value = localIsoDate();
  await loadAccounts();
  $("#householdEntryForm")?.addEventListener("submit", saveEntry);
  $("#householdOpenForm")?.addEventListener("click", () => {
    resetForm();
    openEntryDialog();
  });
  $("#householdCancelEdit")?.addEventListener("click", closeEntryDialog);
  $("#householdDialogClose")?.addEventListener("click", closeEntryDialog);
  $("#householdEntryDialog")?.addEventListener("cancel", (event) => {
    event.preventDefault();
    closeEntryDialog();
  });
  $("#householdPrevMonth")?.addEventListener("click", () => stepMonth(-1));
  $("#householdNextMonth")?.addEventListener("click", () => stepMonth(1));
  $("#householdMonth")?.addEventListener("change", () => loadMonth().catch((error) => setStatus(error.message, true)));
  $("#householdAccountFilter")?.addEventListener("change", () => loadMonth().catch((error) => setStatus(error.message, true)));
  $("#householdAccountList")?.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-account-filter]");
    if (!chip) return;
    $("#householdAccountFilter").value = chip.dataset.accountFilter;
    loadMonth().catch((error) => setStatus(error.message, true));
  });
  $("#householdManageAccounts")?.addEventListener("click", () => {
    resetAccountForm();
    openAccountDialog();
  });
  $("#householdAccountForm")?.addEventListener("submit", saveAccount);
  $("#householdAccountCancelEdit")?.addEventListener("click", resetAccountForm);
  $("#householdAccountDialogClose")?.addEventListener("click", closeAccountDialog);
  $("#householdAccountDialog")?.addEventListener("cancel", (event) => {
    event.preventDefault();
    closeAccountDialog();
  });
  $("#householdAccountManagerList")?.addEventListener("click", (event) => {
    const button = event.target.closest('[data-action="edit-account"]');
    if (!button) return;
    editAccount(button.closest("[data-account-id]")?.dataset.accountId);
  });
  document.querySelectorAll('input[name="householdType"]').forEach((input) => {
    input.addEventListener("change", () => setDefaultCategory(input.value));
  });
  $("#householdEntryList")?.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-action]");
    if (!button) return;
    if (button.dataset.action === "create") {
      resetForm();
      openEntryDialog();
      return;
    }
    const card = button.closest("[data-id]");
    if (!card) return;
    if (button.dataset.action === "edit") editEntry(card.dataset.id);
    if (button.dataset.action === "delete") deleteEntry(card.dataset.id);
  });
  await loadMonth();
}

try { initUiCore(); } catch (error) { console.error("[HOMARA] ui init failed", error); }
try { initThemeAuto(); } catch (error) { console.error("[HOMARA] theme init failed", error); }
initHousehold().catch((error) => {
  console.error("[HOMARA] household init failed", error);
  setStatus(error.message, true);
});
