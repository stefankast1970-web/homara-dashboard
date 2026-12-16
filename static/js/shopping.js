import { initUiCore } from "./ui_core.js";
import { initThemeAuto } from "./theme_auto.js";
import { initRewardSystem, triggerReward } from "./reward.js";

let shoppingItems = [];
let recipes = [];
let prospectSuggestions = null;
let editingShoppingItemId = null;
let selectedStoreFilter = localStorage.getItem("homara-shopping-store-filter") || "__all__";

const rubricLabels = {
  lebensmittel: "Lebensmittel",
  haushalt: "Haushalt",
  hobby: "Hobby",
  kleidung: "Kleidung",
  gesundheit: "Gesundheit",
  technik: "Technik",
  geschenke: "Geschenke",
  sonstiges: "Sonstiges",
};
const rubricOrder = Object.keys(rubricLabels);
const euroFormatter = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });

const $ = (sel) => document.querySelector(sel);

function safeInit(name, fn) {
  try {
    if (typeof fn === "function") fn();
  } catch (e) {
    console.error(`[HOMARA] init failed: ${name}`, e);
  }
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

function setStatus(selector, text) {
  const el = $(selector);
  if (el) el.textContent = text || "";
}

function quantityLabel(item) {
  const parts = [item.quantity, item.unit].filter(Boolean);
  return parts.length ? parts.join(" ") : "";
}

function editableItemLabel(item) {
  return [quantityLabel(item), item.text].filter(Boolean).join(" ");
}

function plannedCostLabel(item) {
  const cents = Number(item.planned_cost_cents || 0);
  return cents > 0 ? euroFormatter.format(cents / 100) : "";
}

function rubricOptions(selected) {
  return rubricOrder.map((rubric) => `<option value="${rubric}" ${rubric === selected ? "selected" : ""}>${rubricLabels[rubric]}</option>`).join("");
}

function normalizedStore(value) {
  return String(value || "").trim().toLocaleLowerCase("de-DE");
}

function matchesStoreFilter(item, filter) {
  if (filter === "__all__") return true;
  if (filter === "__unassigned__") return !String(item.store || "").trim();
  return normalizedStore(item.store) === normalizedStore(filter);
}

function itemCard(item) {
  const done = item.done ? "is-done" : "";
  if (Number(item.id) === editingShoppingItemId) {
    return `
      <article class="shopping-item shopping-item-editing ${done}" data-id="${item.id}">
        <form class="shopping-item-edit-form">
          <label class="sr-only" for="shoppingItemEdit-${item.id}">Artikel und Menge bearbeiten</label>
          <input id="shoppingItemEdit-${item.id}" class="shopping-item-edit-input" type="text" value="${escapeHtml(editableItemLabel(item))}" required autocomplete="off">
          <select class="shopping-item-edit-rubric" aria-label="Rubrik">${rubricOptions(item.rubric || "sonstiges")}</select>
          <input class="shopping-item-edit-store" type="text" value="${escapeHtml(item.store || "")}" maxlength="120" placeholder="Geplant bei" aria-label="Geplant bei">
          <input class="shopping-item-edit-cost" type="number" min="0" step="0.01" value="${Number(item.planned_cost_cents || 0) ? (Number(item.planned_cost_cents) / 100).toFixed(2) : ""}" placeholder="Kosten" aria-label="Geplante Kosten">
          <div class="shopping-item-edit-actions">
            <button class="btn primary" type="submit" data-action="save-edit">Speichern</button>
            <button class="btn ghost" type="button" data-action="cancel-edit">Abbrechen</button>
          </div>
        </form>
      </article>
    `;
  }
  const source = item.source_label
    ? `<div class="shopping-source">${escapeHtml(item.source_label)}</div>`
    : "";
  const quantity = quantityLabel(item);
  const details = [item.store ? `bei ${item.store}` : "", plannedCostLabel(item)].filter(Boolean);
  return `
    <article class="shopping-item ${done}" data-id="${item.id}">
      <label class="shopping-item-toggle">
        <input type="checkbox" data-action="done" ${item.done ? "checked" : ""} aria-label="${escapeHtml(item.text)} ${item.done ? "wieder oeffnen" : "erledigen"}">
        <span class="shopping-item-copy">
          <span class="shopping-item-title">${escapeHtml(item.text)}</span>
          ${source}
          ${details.length ? `<span class="shopping-item-plan">${escapeHtml(details.join(" · "))}</span>` : '<span class="shopping-item-plan is-empty">Ort und Kosten noch offen</span>'}
        </span>
        ${quantity ? `<span class="shopping-item-quantity">${escapeHtml(quantity)}</span>` : ""}
      </label>
      <div class="shopping-item-actions">
        <button class="btn ghost shopping-edit" type="button" data-action="edit" aria-label="${escapeHtml(item.text)} bearbeiten">
          <span class="shopping-edit-label">Bearbeiten</span>
          <span class="shopping-edit-icon" aria-hidden="true">&#9998;</span>
        </button>
        <button class="btn ghost shopping-delete" type="button" data-action="delete" aria-label="${escapeHtml(item.text)} entfernen">
          <span class="shopping-delete-label">Entfernen</span>
          <span class="shopping-delete-icon" aria-hidden="true">&times;</span>
        </button>
      </div>
    </article>
  `;
}

function renderNutrition(hint) {
  const el = $("#shoppingNutrition");
  if (!el) return;
  const tone = hint?.tone || "calm";
  el.className = `card shopping-nutrition-card tone-${tone}`;
  el.innerHTML = `
    <div class="mantra-label">Ausgewogenheit</div>
    <div class="shopping-hint-title">${escapeHtml(hint?.title || "Einkaufsimpuls")}</div>
    <div class="meta">${escapeHtml(hint?.text || "")}</div>
  `;
}

function renderShoppingList() {
  const el = $("#shoppingList");
  const completedSection = $("#shoppingCompletedSection");
  const completedList = $("#shoppingCompletedList");
  const completedCount = $("#shoppingCompletedCount");
  if (!el || !completedSection || !completedList) return;

  const allActiveItems = shoppingItems.filter((item) => !item.done);
  const allCompletedItems = shoppingItems.filter((item) => item.done);
  const storeOptions = ["Rewe", "Edeka", "Aldi", "Lidl", "Amazon", "IKEA", ...shoppingItems.map((item) => item.store).filter(Boolean)];
  const storeList = $("#shoppingStoreOptions");
  if (storeList) {
    storeList.innerHTML = [...new Set(storeOptions)].sort((a, b) => a.localeCompare(b, "de"))
      .map((store) => `<option value="${escapeHtml(store)}"></option>`).join("");
  }

  const actualStores = new Map();
  shoppingItems.forEach((item) => {
    const store = String(item.store || "").trim();
    if (store && !actualStores.has(normalizedStore(store))) actualStores.set(normalizedStore(store), store);
  });
  const availableStores = [...actualStores.values()].sort((a, b) => a.localeCompare(b, "de"));
  if (!["__all__", "__unassigned__", ...availableStores].some((value) => normalizedStore(value) === normalizedStore(selectedStoreFilter))) {
    selectedStoreFilter = "__all__";
  }
  const storeFilter = $("#shoppingStoreFilter");
  if (storeFilter) {
    storeFilter.innerHTML = `<option value="__all__">Alle Orte</option><option value="__unassigned__">Noch nicht festgelegt</option>${availableStores.map((store) => `<option value="${escapeHtml(store)}">${escapeHtml(store)}</option>`).join("")}`;
    storeFilter.value = selectedStoreFilter;
  }

  const activeItems = allActiveItems.filter((item) => matchesStoreFilter(item, selectedStoreFilter));
  const completedItems = allCompletedItems.filter((item) => matchesStoreFilter(item, selectedStoreFilter));

  const plannedTotal = activeItems.reduce((sum, item) => sum + Number(item.planned_cost_cents || 0), 0);
  $("#shoppingPlannedTotal").textContent = euroFormatter.format(plannedTotal / 100);
  const totalLabel = $("#shoppingPlannedTotalLabel");
  if (totalLabel) totalLabel.textContent = selectedStoreFilter === "__all__" ? "Gesamt geplant" : selectedStoreFilter === "__unassigned__" ? "Noch ohne Ort" : `${selectedStoreFilter} geplant`;
  const groups = rubricOrder.map((rubric) => ({
    rubric,
    items: activeItems.filter((item) => (item.rubric || "sonstiges") === rubric),
  })).filter((group) => group.items.length);

  el.innerHTML = activeItems.length
    ? `<div class="shopping-active-head"><span>Geplante Einkaeufe</span><em>${activeItems.length} Artikel</em></div>
       <div class="shopping-rubric-groups">${groups.map((group) => {
         const total = group.items.reduce((sum, item) => sum + Number(item.planned_cost_cents || 0), 0);
         return `<section class="shopping-category" data-rubric="${group.rubric}">
           <header class="shopping-category-head">
             <span>${rubricLabels[group.rubric]}</span>
             <em>${group.items.length} Artikel · ${euroFormatter.format(total / 100)}</em>
           </header>
           <div class="shopping-category-items">${group.items.map(itemCard).join("")}</div>
         </section>`;
       }).join("")}</div>`
    : '<div class="card shopping-empty">Alles erledigt. Du kannst direkt etwas Neues notieren.</div>';

  completedSection.hidden = completedItems.length === 0;
  completedList.innerHTML = completedItems.map(itemCard).join("");
  if (completedCount) completedCount.textContent = `${completedItems.length} Artikel`;
}

function parseQuickShoppingText(value) {
  const raw = String(value || "").trim();
  if (!raw) return { text: "", quantity: "", unit: "" };

  const measured = raw.match(/^(\d+(?:[,.]\d+)?)\s*(kg|g|l|ml|cl|stk\.?|stueck|stück|packung|pkg\.?|dose|dosen|flasche|flaschen)\s+(.+)$/iu);
  if (measured) {
    return {
      quantity: measured[1],
      unit: measured[2],
      text: measured[3].trim(),
    };
  }

  const counted = raw.match(/^(\d+(?:[,.]\d+)?)\s*(?:x|×)?\s+(.+)$/u);
  if (counted) {
    return {
      quantity: counted[1],
      unit: "",
      text: counted[2].trim(),
    };
  }

  return { text: raw, quantity: "", unit: "" };
}

function ingredientLine(text) {
  const raw = String(text || "").trim();
  const match = raw.match(/^(\d+(?:[,.]\d+)?)\s*([a-zA-ZäöüÄÖÜß]+)?\s+(.+)$/);
  if (!match) {
    return { text: raw, quantity: "", unit: "", category: "sonstiges" };
  }
  return {
    quantity: match[1],
    unit: match[2] || "",
    text: match[3].trim(),
    category: "sonstiges",
  };
}

function parseIngredients() {
  return ($("#recipeIngredients")?.value || "")
    .split("\n")
    .map(ingredientLine)
    .filter((item) => item.text);
}

function recipeCard(recipe) {
  const ingredients = (recipe.ingredients || [])
    .map((item) => {
      const quantity = quantityLabel(item);
      return `<li>${escapeHtml(quantity ? `${quantity} ${item.text}` : item.text)}</li>`;
    })
    .join("");
  return `
    <article class="card recipe-card" data-id="${recipe.id}">
      <div class="recipe-card-head">
        <div>
          <div class="recipe-title">${escapeHtml(recipe.title)}</div>
          <div class="meta">${recipe.servings} Portionen</div>
        </div>
        <button class="btn ghost recipe-delete" data-action="delete" type="button">Loeschen</button>
      </div>
      ${recipe.notes ? `<div class="recipe-notes">${escapeHtml(recipe.notes)}</div>` : ""}
      <ul class="recipe-ingredients">${ingredients}</ul>
      <div class="recipe-actions">
        <input type="number" min="1" value="${recipe.servings}" aria-label="Portionen">
        <button class="btn primary" data-action="shopping" type="button">Auf Einkaufsliste</button>
      </div>
    </article>
  `;
}

function renderRecipes() {
  const el = $("#recipeList");
  if (!el) return;
  el.innerHTML = recipes.length
    ? recipes.map(recipeCard).join("")
    : '<div class="card shopping-empty">Noch keine Rezepte gespeichert.</div>';
}

function renderProspectPreview() {
  const el = $("#prospectPreview");
  if (!el) return;
  if (!prospectSuggestions) {
    el.classList.add("hidden");
    el.innerHTML = "";
    return;
  }
  const items = (prospectSuggestions.shopping_items || [])
    .map((item, idx) => `
      <li>
        <span>${escapeHtml(quantityLabel(item) ? `${quantityLabel(item)} ${item.text}` : item.text)}</span>
        <button class="btn ghost" data-action="add-prospect-item" data-index="${idx}" type="button">+</button>
      </li>
    `)
    .join("");
  const recipeItems = (prospectSuggestions.recipes || [])
    .map((recipe, idx) => `
      <article class="prospect-recipe">
        <strong>${escapeHtml(recipe.title)}</strong>
        <span>${escapeHtml(recipe.notes || "")}</span>
        <button class="btn ghost" data-action="add-prospect-recipe" data-index="${idx}" type="button">Speichern</button>
      </article>
    `)
    .join("");
  el.classList.remove("hidden");
  el.innerHTML = `
    <div class="prospect-summary">${escapeHtml(prospectSuggestions.summary || "Vorschlaege aus dem Prospekt.")}</div>
    <div class="prospect-preview-actions">
      <button class="btn primary" data-action="add-all-prospect-items" type="button">Artikel uebernehmen</button>
      <button class="btn ghost" data-action="save-all-prospect-recipes" type="button">Rezepte speichern</button>
    </div>
    ${items ? `<ul class="prospect-items">${items}</ul>` : ""}
    ${recipeItems ? `<div class="prospect-recipes">${recipeItems}</div>` : ""}
  `;
}

async function loadShopping() {
  const data = await fetchJson("/api/shopping-items");
  shoppingItems = Array.isArray(data.items) ? data.items : [];
  if (editingShoppingItemId !== null && !shoppingItems.some((item) => Number(item.id) === editingShoppingItemId)) {
    editingShoppingItemId = null;
  }
  renderNutrition(data.nutrition_hint);
  renderShoppingList();
}

async function loadRecipes() {
  const data = await fetchJson("/api/recipes");
  recipes = Array.isArray(data.recipes) ? data.recipes : [];
  renderRecipes();
}

async function addShoppingItem() {
  const item = parseQuickShoppingText($("#shoppingText")?.value || "");
  if (!item.text) return;
  await fetchJson("/api/shopping-items", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ...item,
      rubric: $("#shoppingRubric")?.value || "sonstiges",
      store: $("#shoppingStore")?.value.trim() || "",
      planned_cost: $("#shoppingCost")?.value || "",
    }),
  });
  $("#shoppingText").value = "";
  $("#shoppingStore").value = "";
  $("#shoppingCost").value = "";
  setStatus("#shoppingStatus", "");
  await loadShopping();
  $("#shoppingText")?.focus();
}

async function addRecipe() {
  const title = $("#recipeTitle")?.value.trim() || "";
  const ingredients = parseIngredients();
  if (!title || !ingredients.length) {
    setStatus("#recipeStatus", "Rezeptname und mindestens eine Zutat fehlen.");
    return;
  }
  await fetchJson("/api/recipes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      title,
      servings: $("#recipeServings")?.value || 1,
      notes: $("#recipeNotes")?.value.trim() || "",
      ingredients,
    }),
  });
  $("#recipeTitle").value = "";
  $("#recipeServings").value = "2";
  $("#recipeNotes").value = "";
  $("#recipeIngredients").value = "";
  setStatus("#recipeStatus", "");
  await loadRecipes();
}

async function createRecipeFromData(recipe) {
  await fetchJson("/api/recipes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      title: recipe.title,
      servings: recipe.servings || 2,
      notes: recipe.notes || "",
      ingredients: recipe.ingredients || [],
    }),
  });
}

async function createShoppingItemFromData(item, sourceLabel = "Prospekt") {
  await fetchJson("/api/shopping-items", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      text: item.text,
      quantity: item.quantity || "",
      unit: item.unit || "",
      category: item.category || "sonstiges",
      source_type: "prospect",
      source_label: sourceLabel,
    }),
  });
}

async function suggestFromProspect() {
  const url = $("#prospectUrl")?.value.trim() || "";
  const text = $("#prospectText")?.value.trim() || "";
  const pdf = $("#prospectPdf")?.files?.[0] || null;
  if (!url && !text && !pdf) {
    setStatus("#prospectStatus", "PDF, Link oder Prospekttext fehlt.");
    return;
  }
  setStatus("#prospectStatus", "HOMARA denkt kurz nach...");
  prospectSuggestions = null;
  renderProspectPreview();
  try {
    if (pdf) {
      const form = new FormData();
      form.append("pdf", pdf);
      prospectSuggestions = await fetchJson("/api/shopping/prospect-suggestions", {
        method: "POST",
        body: form,
      });
    } else {
      prospectSuggestions = await fetchJson("/api/shopping/prospect-suggestions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, text }),
      });
    }
    setStatus("#prospectStatus", prospectSuggestions.source === "ollama" ? "Vorschlag erstellt." : "Einfacher Vorschlag erstellt.");
    renderProspectPreview();
  } catch (e) {
    setStatus("#prospectStatus", e.message || "Prospekt konnte nicht verarbeitet werden.");
  }
}

async function patchShoppingItem(id, payload) {
  await fetchJson(`/api/shopping-items/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

async function deleteShoppingItem(id) {
  await fetchJson(`/api/shopping-items/${id}`, { method: "DELETE" });
}

async function clearDoneShoppingItems() {
  const data = await fetchJson("/api/shopping-items/completed", { method: "DELETE" });
  editingShoppingItemId = null;
  setStatus("#shoppingStatus", data.count ? `${data.count} erledigte Artikel geloescht.` : "Keine erledigten Artikel.");
  await loadShopping();
}

async function deleteRecipe(id) {
  await fetchJson(`/api/recipes/${id}`, { method: "DELETE" });
}

async function addRecipeToShopping(id, servings) {
  const data = await fetchJson(`/api/recipes/${id}/shopping-items`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ servings }),
  });
  triggerReward({
    title: "Einkaufsliste erweitert",
    text: `${data.count || 0} Zutaten uebernommen.`,
  });
}

function wireEvents() {
  const shoppingMain = document.querySelector(".shopping-main");
  $("#shoppingAddForm")?.addEventListener("submit", (e) => {
    e.preventDefault();
    addShoppingItem();
  });
  $("#shoppingClearDoneBtn")?.addEventListener("click", clearDoneShoppingItems);
  $("#shoppingStoreFilter")?.addEventListener("change", (event) => {
    selectedStoreFilter = event.target.value || "__all__";
    localStorage.setItem("homara-shopping-store-filter", selectedStoreFilter);
    renderShoppingList();
  });
  $("#recipeAddBtn")?.addEventListener("click", addRecipe);
  $("#prospectSuggestBtn")?.addEventListener("click", suggestFromProspect);

  shoppingMain?.addEventListener("change", async (e) => {
    const item = e.target.closest("[data-id]");
    if (!item || e.target.dataset.action !== "done") return;
    const id = Number(item.dataset.id);
    const current = shoppingItems.find((entry) => Number(entry.id) === id);
    await patchShoppingItem(id, { done: e.target.checked });
    if (e.target.checked && current && !current.done) {
      triggerReward({ title: "Einkauf erledigt", text: `${current.text} abgehakt.` });
    }
    await loadShopping();
  });

  shoppingMain?.addEventListener("submit", async (e) => {
    const form = e.target.closest(".shopping-item-edit-form");
    if (!form) return;
    e.preventDefault();
    const item = form.closest("[data-id]");
    const input = form.querySelector(".shopping-item-edit-input");
    const parsed = parseQuickShoppingText(input?.value || "");
    if (!item || !parsed.text) return;
    await patchShoppingItem(Number(item.dataset.id), {
      ...parsed,
      rubric: form.querySelector(".shopping-item-edit-rubric")?.value || "sonstiges",
      store: form.querySelector(".shopping-item-edit-store")?.value.trim() || "",
      planned_cost: form.querySelector(".shopping-item-edit-cost")?.value || "",
    });
    editingShoppingItemId = null;
    setStatus("#shoppingStatus", "Artikel aktualisiert.");
    await loadShopping();
  });

  shoppingMain?.addEventListener("click", async (e) => {
    const button = e.target.closest("button[data-action]");
    const item = button?.closest("[data-id]");
    if (!button || !item) return;
    const id = Number(item.dataset.id);
    if (button.dataset.action === "edit") {
      editingShoppingItemId = id;
      renderShoppingList();
      requestAnimationFrame(() => {
        const input = document.querySelector(`.shopping-item[data-id="${id}"] .shopping-item-edit-input`);
        input?.focus();
        input?.select();
      });
    }
    if (button.dataset.action === "cancel-edit") {
      editingShoppingItemId = null;
      renderShoppingList();
    }
    if (button.dataset.action === "delete") {
      await deleteShoppingItem(id);
      if (editingShoppingItemId === id) editingShoppingItemId = null;
      await loadShopping();
    }
  });

  $("#recipeList")?.addEventListener("click", async (e) => {
    const button = e.target.closest("button[data-action]");
    const card = button?.closest("[data-id]");
    if (!button || !card) return;
    const id = Number(card.dataset.id);
    if (button.dataset.action === "delete") {
      await deleteRecipe(id);
      await loadRecipes();
    }
    if (button.dataset.action === "shopping") {
      const servings = card.querySelector("input")?.value || undefined;
      await addRecipeToShopping(id, servings);
      await loadShopping();
    }
  });

  $("#prospectPreview")?.addEventListener("click", async (e) => {
    const button = e.target.closest("button[data-action]");
    if (!button || !prospectSuggestions) return;
    const action = button.dataset.action;
    const idx = Number(button.dataset.index);

    if (action === "add-prospect-item") {
      const item = prospectSuggestions.shopping_items?.[idx];
      if (item) {
        await createShoppingItemFromData(item);
        await loadShopping();
      }
    }
    if (action === "add-all-prospect-items") {
      for (const item of prospectSuggestions.shopping_items || []) {
        await createShoppingItemFromData(item);
      }
      triggerReward({ title: "Prospekt uebernommen", text: "Einkaufsliste wurde erweitert." });
      await loadShopping();
    }
    if (action === "add-prospect-recipe") {
      const recipe = prospectSuggestions.recipes?.[idx];
      if (recipe) {
        await createRecipeFromData(recipe);
        await loadRecipes();
      }
    }
    if (action === "save-all-prospect-recipes") {
      for (const recipe of prospectSuggestions.recipes || []) {
        await createRecipeFromData(recipe);
      }
      triggerReward({ title: "Rezeptideen gespeichert", text: "Prospektideen sind jetzt bei den Rezepten." });
      await loadRecipes();
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  safeInit("ui_core", initUiCore);
  safeInit("theme_auto", initThemeAuto);
  safeInit("reward", initRewardSystem);
  wireEvents();
  await Promise.all([loadShopping(), loadRecipes()]);
});
