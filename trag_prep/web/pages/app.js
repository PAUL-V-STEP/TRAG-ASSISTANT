const SCREENS = [
  ["overview", "Обзор"],
  ["rules", "Правила очистки"],
  ["decisions", "Решения"],
  ["glossary", "Глоссарий"],
  ["queries", "Варианты запросов"],
  ["text", "Текст"],
  ["chunking", "Настройка нарезки"],
  ["chunks", "Чанки"],
  ["files", "Файлы"],
  ["stats", "Статистика и журнал"],
  ["prompts", "Промпты"],
];

let state = null;
let help = null;
let screen = "overview";
let dirty = false;
let currentDecision = null;
let currentChunk = 0;
let editorParagraph = "";
let currentPrompt = "P1";
let runTimer = null;
let lastBuild = null;
let runMinimized = false;
let glossaryDraft = null;
let glossarySort = {field: "canonical", dir: 1};
let glossaryCurrent = null;
let glossaryPopup = null;
let glossaryFilter = null;
let glossaryShowExcluded = false;
let queriesDraft = null;
let queriesSort = {field: "canonical", dir: 1};
let queriesCurrent = null;
let queriesPopup = null;
let queriesLoadNote = "";
let decisionPage = 0;
let glossaryPage = 0;
let queriesPage = 0;
const PAGE_SIZE = 40;

async function boot() {
  help = await (await fetch("/api/help")).json();
  await reload();
  document.getElementById("tipClose").onclick = closeTip;
  bindHelp(document.getElementById("editor"));
  document.getElementById("editorClose").onclick = closeEditor;
  document.getElementById("editorSave").onclick = saveEditor;
  document.getElementById("runMin").onclick = toggleRunPanel;
  document.getElementById("runClose").onclick = closeRunPanel;
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeTip();
      closeEditor();
    }
  });
  window.addEventListener("beforeunload", (event) => {
    if (!dirty) return;
    event.preventDefault();
    event.returnValue = "";
  });
  const pageTop = document.getElementById("pageTop");
  pageTop.onclick = () => window.scrollTo({top: 0, behavior: "smooth"});
  window.addEventListener("scroll", drawPageTop);
  document.addEventListener("mousedown", (event) => {
    const tip = document.getElementById("tip");
    if (tip && !tip.hidden && !tip.contains(event.target) && !event.target.closest(".q")) closeTip();
    if (glossaryPopup && !event.target.closest(".glossary-popup") && event.target !== glossaryPopup.input) closeGlossaryPopup();
    if (queriesPopup && !event.target.closest(".glossary-popup") && event.target !== queriesPopup.input) closeQueriesPopup();
  });
  drawPageTop();
}

function drawPageTop() {
  const pageTop = document.getElementById("pageTop");
  if (!pageTop) return;
  const longPage = document.documentElement.scrollHeight > window.innerHeight + 80;
  pageTop.hidden = !(longPage && window.scrollY > 160);
}

async function reload() {
  state = await (await fetch("/api/state")).json();
  glossaryDraft = null;
  glossaryFilter = null;
  queriesDraft = null;
  queriesLoadNote = "";
  const warn = document.getElementById("warn");
  warn.hidden = !state.brand_warning;
  warn.textContent = state.brand_warning || "";
  const stale = document.getElementById("stale");
  stale.hidden = true;
  renderMenu();
  render();
  drawStatus();
  drawRun(state.progress || {});
  if ((state.progress || {}).status === "running") watchRun();
}

function renderMenu() {
  const menu = document.getElementById("menu");
  menu.innerHTML = "";
  for (const [id, title] of SCREENS) {
    const button = document.createElement("button");
    const extra = id === "decisions" ? ` (${state.open_questions})` : "";
    button.textContent = title + extra;
    button.className = id === screen ? "active" : "";
    button.onclick = () => go(id);
    menu.appendChild(button);
  }
}

function go(id) {
  if (dirty && !confirm("Есть несохранённые изменения. Уйти с экрана?")) return;
  dirty = false;
  if (screen === "glossary") glossaryDraft = null;
  if (screen === "queries") {
    queriesDraft = null;
    queriesLoadNote = "";
  }
  screen = id;
  renderMenu();
  render();
}

function render() {
  document.getElementById("purpose").textContent = help.purpose[screen] || "";
  document.getElementById("todo").textContent = help.todo[screen] || "";
  document.getElementById("error").hidden = true;
  drawStatus();
  drawRun((state && state.progress) || {});
  const view = document.getElementById("view");
  const draw = {
    overview, rules, decisions, glossary, queries, text, chunking, chunks, files, stats, prompts,
  }[screen];
  closeTip();
  view.innerHTML = "";
  draw(view);
  bindHelp(view);
  drawPageTop();
}

function helpMark(id) {
  return `<button type="button" class="q" data-help="${id}" aria-label="Справка">?</button>`;
}

function overview(view) {
  const doc = state.document;
  const files = state.source_files || [];
  const options = files.map((name) => `<option value="${escapeHtml(name)}"${name === doc.source ? " selected" : ""}>${escapeHtml(name)}</option>`).join("");
  const finalYes = state.open_questions === 0 && state.final_manifest && state.final_manifest.final;
  const buildLine = `Финальная сборка: ${finalYes ? "ДА" : "НЕТ"}`;
  view.innerHTML = `
    <div class="card">
      <p class="field-actions"><label>Исходный файл: <select id="source">${options || `<option value="">нет файлов .docx</option>`}</select></label>${helpMark("overview_source")}</p>
      <p class="overview-actions">
        <button id="saveSource">Загрузить</button>
        <button class="primary" id="build">Собрать</button>
        <button id="buildAi">Собрать с ИИ</button>
        <button id="clearBuild">Удалить сборку</button>
        ${helpMark("overview_actions")}
      </p>
      <p class="overview-questions">
        <span>Открытых вопросов: <strong>${state.open_questions}</strong></span>
        <button id="first">К вопросам</button>
        ${helpMark("overview_questions")}
      </p>
      <p>${buildLine}</p>
      <p>Чанков: ${state.chunks.length}. Ссылок: ${state.links.length}.</p>
      <p>Абзацев: ${(state.inspect && state.inspect.paragraphs) || 0}. Рисунков: ${(state.inspect && state.inspect.drawings) || (state.figures || []).length}. Таблиц: ${(state.inspect && state.inspect.tables) || (state.tables || []).length}.</p>
      <p>Знаков: ${(state.inspect && state.inspect.chars) || 0}. Частей P1: ${((state.parts_summary || {}).P1 || {}).parts || 0}.</p>
      <p class="field-actions"><button id="showFigures">Таблица рисунков</button> <button id="showTables">Каталог таблиц</button></p>
      <pre id="catalogOut"></pre>
      <p>Список файлов .docx из папки проекта. Хеш: <span class="muted">${escapeHtml(doc.sha256 || "")}</span></p>
      <p>Профиль: ${escapeHtml(doc.profile || "")}. Вид разделов: ${escapeHtml(doc.section_style || "")}.</p>
      <p>Критичные слова: ${escapeHtml((doc.critical_words || []).join(", "))}</p>
      <p class="field-actions">Не изменять: ${escapeHtml((doc.protected || []).join(", "))}${helpMark("overview_status")}</p>
    </div>`;
  view.querySelector("#build").onclick = () => runBuild();
  view.querySelector("#buildAi").onclick = () => runAllPrompts();
  view.querySelector("#clearBuild").onclick = () => clearBuild();
  view.querySelector("#first").onclick = () => go("decisions");
  view.querySelector("#saveSource").onclick = () => post({action: "source", source: view.querySelector("#source").value});
  view.querySelector("#showFigures").onclick = () => {
    view.querySelector("#catalogOut").textContent = (state.figures || []).map((row) => `${row.number}. ${row.filename || ""} · ${row.caption || ""} · ${row.place || ""}`).join("\n") || "Рисунков нет.";
  };
  view.querySelector("#showTables").onclick = () => {
    view.querySelector("#catalogOut").textContent = (state.tables || []).map((row) => `${row.number}. ${row.place || row.id || ""} · столбцов ${row.cols} · строк ${row.rows} · угол ${row.corner || ""} · ${(row.column_names || []).join(", ")} · ${(row.row_names || []).join(", ")} · ${row.caption || ""}`).join("\n") || "Таблиц нет.";
  };
}

function rules(view) {
  const rows = state.rules.map((rule) => {
    const on = rule.enabled !== false;
    const examples = ((rule.tests || {}).change || []).map((pair) =>
      `<p class="example">было: ${escapeHtml(pair[0])}\nстало: ${escapeHtml(pair[1])}</p>`
    ).join("") || "<p class='muted'>Примера нет</p>";
    return `<tr>
      <td><button class="${on ? "rule-on" : "rule-off"}" data-rule="${rule.id}" data-enabled="${on ? "1" : "0"}">${on ? "вкл" : "выкл"}</button></td>
      <td>${rule.id}</td><td>${escapeHtml(rule.name || "")}</td>
      <td>${rule.level}</td><td>${rule.kind || ""}</td><td>${examples}</td></tr>`;
  }).join("");
  view.innerHTML = `<table><thead><tr><th>Вкл. ${helpMark("enabled")}</th><th>Номер</th><th>Название</th><th>Уровень</th><th>Вид</th><th>Пример ${helpMark("rules_example")}</th></tr></thead><tbody>${rows}</tbody></table>`;
  view.querySelectorAll("[data-rule]").forEach((button) => {
    button.onclick = () => post({
      action: "rule_toggle",
      id: button.dataset.rule,
      enabled: button.dataset.enabled !== "1",
    });
  });
}

function pageOf(items, page) {
  const pages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
  const current = Math.min(Math.max(0, page), pages - 1);
  return {items: items.slice(current * PAGE_SIZE, current * PAGE_SIZE + PAGE_SIZE), page: current, pages, total: items.length};
}

function pageBar(name, page) {
  if (page.pages <= 1) return "";
  return `<p class="field-actions"><button data-page="${name}" data-dir="-1" ${page.page ? "" : "disabled"}>Назад</button> <span>Страница ${page.page + 1} из ${page.pages}. Всего ${page.total}.</span> <button data-page="${name}" data-dir="1" ${page.page + 1 < page.pages ? "" : "disabled"}>Дальше</button></p>`;
}

function bindPages(view, redraw) {
  view.querySelectorAll("[data-page]").forEach((button) => {
    button.onclick = () => {
      const step = Number(button.dataset.dir);
      if (button.dataset.page === "decisions") decisionPage += step;
      if (button.dataset.page === "glossary") glossaryPage += step;
      if (button.dataset.page === "queries") queriesPage += step;
      redraw();
    };
  });
}

function decisions(view) {
  const all = (state.decisions || []).filter((row) => row.status !== "approved" && row.status !== "rejected");
  const page = pageOf(all, decisionPage);
  decisionPage = page.page;
  const rows = page.items;
  if (!rows.some((row) => row.id === currentDecision) && rows.length) currentDecision = rows[0].id;
  const list = rows.map((row) => `<button data-id="${row.id}">${row.id} · ${escapeHtml(row.target || "")} · ${row.status}</button>`).join("");
  const row = rows.find((item) => item.id === currentDecision) || rows[0];
  view.innerHTML = `<div class="split"><div>${pageBar("decisions", page)}${list || "<p>Вопросов нет. Сначала выполните сборку.</p>"}</div><div class="card" id="card"></div></div>`;
  bindPages(view, () => decisions(view));
  view.querySelectorAll("[data-id]").forEach((button) => {
    button.onclick = () => { currentDecision = button.dataset.id; decisions(view); };
  });
  if (!row) return;
  const place = decisionPlace(row);
  const parts = (row.parts && row.parts.length ? row.parts : place.parts) || [];
  const quotes = parts.length
    ? parts.map((part, index) => `<p>Исходная строка ${index + 1}: ${escapeHtml(part)}</p>`).join("")
    : (row.quotes || []).map((quote, index) => `<p>Цитата ${index + 1}: ${escapeHtml(quote.text || "")}</p>`).join("");
  const step = stepReference(place.text || ((row.quotes || [])[0] || {}).text || "");
  const termLink = (row.options || []).includes("Верно");
  const sections = sectionChoices();
  view.querySelector("#card").innerHTML = `
    <p>${row.id} · ${escapeHtml(row.target || "")} · ${row.found_by} · ${row.status}</p>
    ${row.note ? `<p>${escapeHtml(row.note)}</p>` : ""}
    <p>${escapeHtml(step ? step.question : row.question)}</p>
    ${quotes}
    ${parts.length ? `<p class="muted">Склеенный текст</p>` : ""}
    ${step ? `<p>${escapeHtml(step.line)}</p>` : ""}
    ${termLink ? `<p>Предполагаемый раздел: ${escapeHtml(sectionTitle(row.target))}</p>
    <p class="muted">Это вопрос о ссылке. Текст строки не меняется.</p>
    <p><label>Причина ${helpMark("reason")}<input id="reason" value="${escapeHtml(row.reason || "")}"></label></p>
    <p class="field-actions">
    <button class="primary" id="termYes">Верно</button>
    <button id="termOther">Другой раздел</button>
    <button id="termNo">Это не ссылка</button>
    ${helpMark("decisions_link")}
    </p>
    <p id="otherBox" hidden>
      <label>Раздел <select id="otherSection">${sections.map((item) => `<option value="${escapeHtml(item.number)}">${escapeHtml(item.text)}</option>`).join("")}</select></label>
      <button class="primary" id="termOtherSave">Сохранить раздел</button>
    </p>
    <p class="field-actions">
    <button id="skip">Пропустить</button>
    <button id="next">Следующий вопрос</button>
    ${helpMark("decisions_actions")}
    </p>` : `
    ${place.before ? `<p class="muted">До: ${escapeHtml(place.before)}</p>` : ""}
    <p class="field-actions"><span>Текст ответа</span>${helpMark("decisions_text")}</p>
    <textarea id="edit" class="edit">${escapeHtml(row.value || place.text)}</textarea>
    ${place.after ? `<p class="muted">После: ${escapeHtml(place.after)}</p>` : ""}
    <p><label>Причина ${helpMark("reason")}<input id="reason" value="${escapeHtml(row.reason || "")}"></label></p>
    <p class="field-actions">
    <button id="keep">Оставить</button>
    <button class="primary" id="save">Сохранить</button>
    <button id="skip">Пропустить</button>
    <button id="next">Следующий вопрос</button>
    <button id="external">Внешняя ссылка</button>
    ${row.type === "title" ? `<button id="untitled">Без названия</button>` : ""}
    ${helpMark("decisions_actions")}
    </p>`}`;
  if (termLink) {
    view.querySelector("#termYes").onclick = () => post({action: "decision", id: row.id, answer: "option", value: "Верно", reason: view.querySelector("#reason").value, status: "approved"});
    view.querySelector("#termNo").onclick = () => post({action: "decision", id: row.id, answer: "option", value: "Это не ссылка", reason: view.querySelector("#reason").value, status: "approved"});
    view.querySelector("#termOther").onclick = () => { view.querySelector("#otherBox").hidden = false; };
    view.querySelector("#termOtherSave").onclick = () => post({action: "decision", id: row.id, answer: "custom", value: view.querySelector("#otherSection").value, reason: view.querySelector("#reason").value, status: "approved"});
  } else {
    view.querySelector("#edit").oninput = () => { dirty = true; };
    view.querySelector("#keep").onclick = async () => {
      const kept = row.type === "title" ? "" : place.text;
      await post({action: "decision", id: row.id, answer: "keep", value: kept, reason: view.querySelector("#reason").value, status: "approved"});
      dirty = false;
    };
    view.querySelector("#save").onclick = async () => {
      if (!row.id) {
        showError({happened: "У карточки нет номера.", where: "решения", action: "обновить страницу"});
        return;
      }
      await post({action: "decision", id: row.id, answer: "edit", value: view.querySelector("#edit").value, reason: view.querySelector("#reason").value, status: "approved"});
      dirty = false;
    };
    view.querySelector("#external").onclick = () => post({action: "decision", id: row.id, answer: "external", status: "approved"});
    if (view.querySelector("#untitled")) {
      view.querySelector("#untitled").onclick = () => post({action: "decision", id: row.id, answer: "keep", value: "", reason: view.querySelector("#reason").value, status: "approved"});
    }
  }
  view.querySelector("#skip").onclick = () => post({action: "decision", id: row.id, answer: "defer", status: "deferred"});
  bindHelp(view);
  view.querySelector("#next").onclick = () => {
    const index = rows.findIndex((item) => item.id === row.id);
    currentDecision = rows[(index + 1) % rows.length].id;
    decisions(view);
  };
}

function sectionChoices() {
  return (state.cleaned || [])
    .filter((item) => item.number)
    .map((item) => ({number: String(item.number), text: item.text || String(item.number)}));
}

function sectionTitle(number) {
  const item = (state.cleaned || []).find((row) => String(row.number || "") === String(number || ""));
  return item ? (item.text || String(number)) : String(number || "");
}

function stepReference(text) {
  const match = String(text || "").match(/см\.\s*п\.\s*([А-ЯA-Z])/i);
  if (!match) return null;
  const letter = match[1].toUpperCase();
  const step = (state.cleaned || []).find((item) => item.kind === "step" && item.step_letter === letter);
  if (!step) return {question: `Шаг ${letter} не найден.`, line: `Шаг ${letter} в тексте не найден.`};
  return {
    question: `Ссылка ведёт на шаг ${letter}. Заменить её текстом этого шага?`,
    line: `Шаг ${letter}: ${step.text}`,
  };
}

function decisionPlace(row) {
  const cleaned = state.cleaned || [];
  const quote = ((row.quotes || [])[0] || {}).text || "";
  let index = cleaned.findIndex((item) => item.id === ((row.quotes || [])[0] || {}).paragraph && (!quote || item.text === quote));
  if (index < 0) index = cleaned.findIndex((item) => item.id === row.target && (!quote || item.text === quote));
  if (index < 0 && quote) index = cleaned.findIndex((item) => (item.text || "") === quote);
  if (index < 0 && quote) index = cleaned.findIndex((item) => (item.text || "").includes(quote));
  if (index < 0) return {text: quote, before: "", after: "", parts: row.parts || []};
  return {
    text: cleaned[index].text || "",
    before: index > 0 ? cleaned[index - 1].text || "" : "",
    after: index + 1 < cleaned.length ? cleaned[index + 1].text || "" : "",
    parts: cleaned[index].parts || row.parts || [],
  };
}

const GLOSSARY_TYPES = ["термин", "изделие", "узел", "деталь", "операция", "вид обслуживания", "параметр", "условие", "тема"];
const GLOSSARY_STATUSES = [["proposed", "предложен"], ["approved", "утверждён"], ["rejected", "отклонён"]];

function glossary(view) {
  closeGlossaryPopup();
  const settings = state.glossary_settings || {};
  const rules = glossaryRules();
  if (!glossaryDraft) glossaryDraft = (state.glossary || []).map((row) => ({...row, type: glossaryType(row), filter_keep: !!row.filter_keep}));
  const excluded = glossaryDraft.map((row, index) => rowExcluded(row) ? index : -1).filter((index) => index >= 0);
  if (glossaryShowExcluded && !excluded.length) glossaryShowExcluded = false;
  const visibleAll = glossaryOrder().filter((index) => glossaryShowExcluded ? excluded.includes(index) : !excluded.includes(index));
  const page = pageOf(visibleAll, glossaryPage);
  glossaryPage = page.page;
  const visible = page.items;
  const replaceRows = visible.map((index) => glossaryDraft[index]);
  const replaceAll = replaceRows.length > 0 && replaceRows.every((row) => row.replace_in_text);
  const replaceSome = replaceRows.some((row) => row.replace_in_text);
  const rows = visible.map((index, place) => glossaryRow(index, page.page * PAGE_SIZE + place)).join("");
  const sourceNote = state.glossary_source === "work" ? "<p>Показан рабочий список после сравнения терминов. В базу войдут только утверждённые строки.</p>" : "";
  const abbrMode = ["none", "abbr", "both"].includes(settings.abbr_mode) ? settings.abbr_mode : "both";
  const abbrOptions = [["none", "Без сокращений"], ["abbr", "Только сокращение"], ["both", "Текст и сокращение"]].map(([value, label]) => `<option value="${value}"${abbrMode === value ? " selected" : ""}>${label}</option>`).join("");
  const addCol = glossaryShowExcluded ? `<col class="col-add">` : "";
  const addHead = glossaryShowExcluded ? `<th class="glossary-add">Добавить ${helpMark("glossary_add")}</th>` : "";
  const colspan = glossaryShowExcluded ? 12 : 11;
  view.innerHTML = `<div class="panel">
    <div class="glossary-settings-row">
      <fieldset>
        <legend>Настройки глоссария ${helpMark("glossary_settings")}</legend>
        <p class="field-actions"><label><input type="checkbox" id="useGlossary" ${settings.use_glossary ? "checked" : ""}> Использовать глоссарий</label>${helpMark("glossary_use")}</p>
        <p class="field-actions"><label><input type="checkbox" id="prepareFile" ${settings.prepare_file ? "checked" : ""}> Готовить файл глоссария</label>${helpMark("glossary_prepare")}</p>
        <p class="field-actions"><label>Сокращения <select id="abbrMode">${abbrOptions}</select></label>${helpMark("glossary_abbr")}</p>
        <p class="field-actions"><label><input type="checkbox" id="replaceSynonyms" ${settings.replace_synonyms ? "checked" : ""}> Замена синонимов</label>${helpMark("glossary_replace_synonyms")}</p>
        <p class="field-actions"><button id="saveGlossarySettings">Сохранить настройки</button>${helpMark("glossary_save_settings")}</p>
      </fieldset>
      <fieldset>
        <legend>Настройки фильтра ${helpMark("glossary_filter")}</legend>
        <p class="field-actions"><label>Минимум вхождений <input id="minUses" type="number" min="0" value="${rules.min}"></label>${helpMark("glossary_min_uses")}</p>
        <p class="field-actions"><label><input type="checkbox" id="keepAbbr" ${rules.keepAbbr ? "checked" : ""}> Исключение: есть сокращение</label>${helpMark("glossary_keep_abbr")}</p>
        <p class="field-actions"><label><input type="checkbox" id="keepVariants" ${rules.keepVariants ? "checked" : ""}> Исключение: есть варианты</label>${helpMark("glossary_keep_variants")}</p>
        <p class="field-actions"><label><input type="checkbox" id="applyFilter" ${rules.apply ? "checked" : ""}> Применить фильтр</label>${helpMark("glossary_apply_filter")}</p>
        <p>${glossaryShowExcluded ? `<button id="showGlossary">Показать глоссарий</button>` : `<button id="showExcluded" ${excluded.length ? "" : "disabled"}>Показать исключённые${excluded.length ? ` (${excluded.length})` : ""}</button>`}</p>
      </fieldset>
    </div>
    ${sourceNote}
    <p>Всего элементов: <strong id="glossaryCount">${visibleAll.length}</strong>. На странице: ${visible.length}. Исключено: <strong>${excluded.length}</strong>.</p>
    ${pageBar("glossary", page)}
    <p class="field-actions"><button id="addTerm">Добавить строку</button> <button id="approveAll">Утвердить все</button> <button id="cancelAll">Отменить все</button> <button id="deleteAll">Удалить всё</button> <button class="primary" id="saveGlossary">Сохранить глоссарий</button>${helpMark("glossary_actions")}</p>
  </div>
  <table class="glossary-table"><colgroup>${addCol}<col class="col-num"><col class="col-uses"><col class="col-term"><col class="col-type"><col class="col-node"><col class="col-abbr"><col class="col-variants"><col class="col-status"><col class="col-replace"><col class="col-merge"><col class="col-delete"></colgroup><thead><tr>${addHead}<th class="glossary-num">№</th><th class="glossary-uses" data-sort="uses">Вхождений${sortMark("uses")}</th><th data-sort="canonical">Термин${sortMark("canonical")}</th><th data-sort="type">Тип${sortMark("type")} ${helpMark("glossary_type")}</th><th data-sort="node">Узел${sortMark("node")} ${helpMark("glossary_node")}</th><th data-sort="abbr">Сокращения${sortMark("abbr")}</th><th data-sort="variants">Варианты${sortMark("variants")} ${helpMark("glossary_variants")}</th><th data-sort="status">Статус${sortMark("status")}</th><th data-sort="replace_in_text"><label class="glossary-head-check">Замена в тексте${sortMark("replace_in_text")} ${helpMark("glossary_replace")}<input type="checkbox" id="replaceAll" ${replaceAll ? "checked" : ""}></label></th><th data-sort="do_not_merge">Не объединять${sortMark("do_not_merge")} ${helpMark("glossary_merge")}</th><th></th></tr></thead><tbody>${rows || `<tr><td colspan="${colspan}">Записей нет</td></tr>`}</tbody></table>`;
  const replaceAllBox = view.querySelector("#replaceAll");
  if (replaceAllBox) {
    replaceAllBox.indeterminate = replaceSome && !replaceAll;
    replaceAllBox.onclick = (event) => event.stopPropagation();
    replaceAllBox.onchange = () => {
      visible.forEach((index) => { glossaryDraft[index].replace_in_text = replaceAllBox.checked; });
      dirty = true;
      glossary(view);
    };
  }
  const readFilter = () => {
    glossaryFilter = {
      min: Number(view.querySelector("#minUses").value),
      keepAbbr: view.querySelector("#keepAbbr").checked,
      keepVariants: view.querySelector("#keepVariants").checked,
      apply: view.querySelector("#applyFilter").checked,
    };
  };
  ["#minUses", "#keepAbbr", "#keepVariants", "#applyFilter"].forEach((selector) => {
    view.querySelector(selector).onchange = () => {
      readFilter();
      glossaryShowExcluded = false;
      glossaryPage = 0;
      glossary(view);
    };
  });
  const showExcluded = view.querySelector("#showExcluded");
  if (showExcluded) showExcluded.onclick = () => { glossaryShowExcluded = true; glossary(view); };
  const showGlossary = view.querySelector("#showGlossary");
  if (showGlossary) showGlossary.onclick = () => { glossaryShowExcluded = false; glossary(view); };
  bindPages(view, () => glossary(view));
  view.querySelector("#saveGlossarySettings").onclick = () => {
    readFilter();
    post({
      action: "glossary_settings",
      settings: {
        use_glossary: view.querySelector("#useGlossary").checked,
        prepare_file: view.querySelector("#prepareFile").checked,
        abbr_mode: view.querySelector("#abbrMode").value,
        replace_synonyms: view.querySelector("#replaceSynonyms").checked,
        min_uses: glossaryFilter.min,
        keep_if_abbr: glossaryFilter.keepAbbr,
        keep_if_variants: glossaryFilter.keepVariants,
        apply_filter: glossaryFilter.apply,
      },
    });
  };
  view.querySelectorAll("[data-field]").forEach((node) => {
    const write = () => {
      const row = glossaryDraft[Number(node.dataset.index)];
      const field = node.dataset.field;
      if (field === "replace_in_text") row[field] = node.checked;
      else if (field === "abbr" || field === "variants" || field === "do_not_merge") row[field] = splitList(node.value);
      else row[field] = node.value;
      dirty = true;
    };
    node.oninput = write;
    node.onchange = write;
    node.addEventListener("focus", () => markGlossaryRow(view, Number(node.dataset.index)));
    node.addEventListener("mousedown", () => {
      markGlossaryRow(view, Number(node.dataset.index));
      if (node.dataset.field === "variants") openGlossaryPopup(node);
      else closeGlossaryPopup();
    });
    if (node.dataset.field === "canonical") {
      fitTermBox(node);
      requestAnimationFrame(() => fitTermBox(node));
      node.addEventListener("input", () => fitTermBox(node));
    }
  });
  bindHelp(view);
  view.querySelectorAll("th[data-sort]").forEach((header) => {
    header.onclick = (event) => {
      if (event.target.closest(".q") || event.target.closest(".glossary-head-check")) return;
      const field = header.dataset.sort;
      if (glossarySort.field === field) glossarySort.dir *= -1;
      else glossarySort = {field, dir: 1};
      glossary(view);
    };
  });
  view.querySelector("#approveAll").onclick = () => setGlossaryStatus("approved", view, visible);
  view.querySelector("#cancelAll").onclick = () => setGlossaryStatus("proposed", view, visible);
  view.querySelector("#deleteAll").onclick = () => {
    if (!glossaryDraft.length) return;
    if (!confirm("Будут удалены все записи глоссария на этом экране. Чтобы удаление попало в файл, после этого нажмите «Сохранить глоссарий». Продолжить?")) return;
    glossaryDraft = [];
    dirty = true;
    glossary(view);
  };
  view.querySelector("#addTerm").onclick = () => {
    glossaryDraft.push({canonical: "", type: "термин", node: "", abbr: [], variants: [], status: "proposed", replace_in_text: false, do_not_merge: [], filter_keep: true});
    dirty = true;
    glossary(view);
  };
  view.querySelector("#saveGlossary").onclick = async () => {
    const entries = glossaryDraft.filter((row) => String(row.canonical || "").trim() && (state.glossary_source === "work" || !rowExcluded(row)));
    const result = await post({action: "glossary_save", entries});
    if (result && result.ok) {
      glossaryDraft = null;
      dirty = false;
    }
  };
  view.querySelectorAll("[data-delete]").forEach((button) => {
    button.onclick = () => {
      glossaryDraft.splice(Number(button.dataset.delete), 1);
      dirty = true;
      glossary(view);
    };
  });
  view.querySelectorAll("[data-add]").forEach((box) => {
    box.onchange = () => {
      glossaryDraft[Number(box.dataset.add)].filter_keep = box.checked;
      dirty = true;
      glossary(view);
    };
  });
}

function glossaryRules() {
  if (glossaryFilter) return glossaryFilter;
  const settings = state.glossary_settings || {};
  glossaryFilter = {
    min: Math.max(0, Number(settings.min_uses || 0)),
    keepAbbr: !!settings.keep_if_abbr,
    keepVariants: !!settings.keep_if_variants,
    apply: !!settings.apply_filter,
  };
  return glossaryFilter;
}

function glossaryType(row) {
  const value = String(row.type || "").trim();
  if (!value || value === "term") return "термин";
  return value;
}

function rowExcluded(row) {
  const rules = glossaryRules();
  if (!rules.apply || row.filter_keep) return false;
  if (termUses(row) >= rules.min) return false;
  if (rules.keepAbbr && (row.abbr || []).some((item) => String(item || "").trim())) return false;
  if (rules.keepVariants && (row.variants || []).some((item) => String(item || "").trim())) return false;
  return true;
}

function glossaryRow(index, place) {
  const row = glossaryDraft[index];
  const type = glossaryType(row);
  const types = GLOSSARY_TYPES.includes(type) ? GLOSSARY_TYPES : [type, ...GLOSSARY_TYPES];
  const typeOptions = types.map((item) => `<option value="${escapeHtml(item)}"${item === type ? " selected" : ""}>${escapeHtml(item)}</option>`).join("");
  const status = row.status || "proposed";
  const statusOptions = GLOSSARY_STATUSES.map(([value, label]) => `<option value="${value}"${status === value ? " selected" : ""}>${label}</option>`).join("");
  const addCell = glossaryShowExcluded ? `<td class="glossary-check"><input type="checkbox" data-add="${index}" ${row.filter_keep ? "checked" : ""} aria-label="Добавить"></td>` : "";
  return `<tr data-row="${index}" class="${glossaryCurrent === index ? "current" : ""}">
    ${addCell}
    <td class="glossary-num">${place + 1}</td>
    <td class="glossary-uses">${termUses(row)}</td>
    <td class="glossary-term"><textarea data-field="canonical" data-index="${index}" rows="1">${escapeHtml(row.canonical || "")}</textarea></td>
    <td><select data-field="type" data-index="${index}">${typeOptions}</select></td>
    <td><input data-field="node" data-index="${index}" value="${escapeHtml(row.node || "")}"></td>
    <td><input data-field="abbr" data-index="${index}" value="${escapeHtml((row.abbr || []).join(", "))}"></td>
    <td><input data-field="variants" data-index="${index}" readonly value="${escapeHtml((row.variants || []).join(", "))}"></td>
    <td><select data-field="status" data-index="${index}">${statusOptions}</select></td>
    <td class="glossary-check"><input type="checkbox" data-field="replace_in_text" data-index="${index}" ${row.replace_in_text ? "checked" : ""}></td>
    <td><input data-field="do_not_merge" data-index="${index}" value="${escapeHtml((row.do_not_merge || []).join(", "))}"></td>
    <td class="glossary-delete-cell"><button type="button" class="glossary-delete" data-delete="${index}" aria-label="Удалить" title="Удалить">×</button></td>
  </tr>`;
}

function splitList(value) {
  return String(value || "").split(",").map((item) => item.trim()).filter(Boolean);
}

function glossaryFieldValue(row, field) {
  if (field === "abbr" || field === "variants" || field === "do_not_merge") return (row[field] || []).join(", ");
  if (field === "replace_in_text") return row.replace_in_text ? "1" : "0";
  if (field === "uses") return String(termUses(row)).padStart(6, "0");
  if (field === "type") return glossaryType(row);
  if (field === "status") return (GLOSSARY_STATUSES.find(([value]) => value === (row.status || "proposed")) || ["", ""])[1];
  return String(row[field] || "");
}

function termUses(row) {
  const forms = [row.canonical, ...(row.variants || []), ...(row.abbr || [])]
    .map((item) => String(item || "").trim())
    .filter(Boolean)
    .sort((left, right) => right.length - left.length);
  const text = (state.cleaned || []).map((item) => item.text || "").join("\n");
  if (!forms.length || !text) return 0;
  const lower = text.toLocaleLowerCase("ru");
  const taken = new Array(text.length).fill(false);
  let count = 0;
  for (const form of forms) {
    const needle = form.toLocaleLowerCase("ru");
    let from = 0;
    while (from <= lower.length - needle.length) {
      const at = lower.indexOf(needle, from);
      if (at < 0) break;
      const end = at + needle.length;
      const before = at === 0 ? "" : text[at - 1];
      const after = end >= text.length ? "" : text[end];
      const free = taken.slice(at, end).every((flag) => !flag);
      if (termBound(before) && termBound(after) && free) {
        for (let index = at; index < end; index += 1) taken[index] = true;
        count += 1;
      }
      from = at + 1;
    }
  }
  return count;
}

function termBound(char) {
  return !char || !/[0-9A-Za-zА-Яа-яЁё-]/.test(char);
}

function glossaryOrder() {
  return glossaryDraft.map((_, index) => index).sort((left, right) => {
    const compared = glossaryFieldValue(glossaryDraft[left], glossarySort.field)
      .localeCompare(glossaryFieldValue(glossaryDraft[right], glossarySort.field), "ru", {sensitivity: "base", numeric: true});
    return compared ? compared * glossarySort.dir : left - right;
  });
}

function sortMark(field) {
  if (glossarySort.field !== field) return "";
  return glossarySort.dir > 0 ? " ↑" : " ↓";
}

function markGlossaryRow(view, index) {
  glossaryCurrent = index;
  view.querySelectorAll(".glossary-table tbody tr").forEach((row) => {
    row.classList.toggle("current", Number(row.dataset.row) === index);
  });
}

function openGlossaryPopup(input) {
  closeGlossaryPopup();
  const box = document.createElement("div");
  box.className = "glossary-popup";
  box.innerHTML = `<textarea>${escapeHtml(input.value)}</textarea>`;
  document.body.appendChild(box);
  const area = box.querySelector("textarea");
  const rect = input.getBoundingClientRect();
  const width = Math.min(420, window.innerWidth - 24);
  box.style.width = `${width}px`;
  box.style.left = `${Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))}px`;
  box.style.top = `${Math.min(rect.bottom + 6, window.innerHeight - 180)}px`;
  area.value = input.value;
  area.focus();
  area.oninput = () => {
    input.value = area.value;
    const row = glossaryDraft[Number(input.dataset.index)];
    row.variants = splitList(area.value);
    dirty = true;
  };
  glossaryPopup = {box, input};
}

function closeGlossaryPopup() {
  if (!glossaryPopup) return;
  glossaryPopup.box.remove();
  glossaryPopup = null;
}

function setGlossaryStatus(status, view, indexes) {
  (indexes || glossaryDraft.map((_, index) => index)).forEach((index) => { glossaryDraft[index].status = status; });
  dirty = true;
  glossary(view);
}

function fitTermBox(box) {
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight + 2}px`;
}

function queries(view) {
  closeQueriesPopup();
  if (!queriesDraft) {
    queriesDraft = (state.query_variants || []).map((row) => ({
      canonical: row.canonical || "",
      abbr: [...(row.abbr || [])],
      variants: [...(row.variants || [])],
      query_variants: [...(row.query_variants || [])],
      status: row.status || "proposed",
    }));
  }
  const visibleAll = queriesOrder();
  const page = pageOf(visibleAll, queriesPage);
  queriesPage = page.page;
  const visible = page.items;
  const rows = visible.map((index, place) => queriesRow(index, place)).join("");
  const note = queriesLoadNote ? `<p>${escapeHtml(queriesLoadNote)}</p>` : "";
  view.innerHTML = `<div class="panel">
    <p>Всего элементов: <strong id="queriesCount">${visibleAll.length}</strong>. На странице: ${visible.length}.</p>
    ${pageBar("queries", page)}
    ${note}
    <p class="field-actions"><button id="loadQueries">Загрузить из P7</button> <button id="addQuery">Добавить строку</button> <button id="approveQueries">Утвердить все</button> <button id="cancelQueries">Отменить все</button> <button id="deleteQueries">Удалить всё</button> <button class="primary" id="saveQueries">Сохранить варианты</button>${helpMark("queries_actions")}</p>
  </div>
  <table class="glossary-table queries-table"><colgroup><col class="col-num"><col class="col-term"><col class="col-query"><col class="col-status"><col class="col-delete"></colgroup><thead><tr><th class="glossary-num">№</th><th data-sort="canonical">Термин${queriesSortMark("canonical")}</th><th data-sort="query_variants">Варианты запросов${queriesSortMark("query_variants")} ${helpMark("queries_variants")}</th><th data-sort="status">Статус${queriesSortMark("status")}</th><th></th></tr></thead><tbody>${rows || `<tr><td colspan="5">Записей нет</td></tr>`}</tbody></table>`;
  bindPages(view, () => queries(view));
  view.querySelectorAll("[data-query-field]").forEach((node) => {
    const write = () => {
      const row = queriesDraft[Number(node.dataset.index)];
      const field = node.dataset.queryField;
      if (field === "query_variants") row[field] = splitList(node.value);
      else row[field] = node.value;
      dirty = true;
    };
    node.oninput = write;
    node.onchange = write;
    node.addEventListener("focus", () => markQueriesRow(view, Number(node.dataset.index)));
    node.addEventListener("mousedown", () => {
      markQueriesRow(view, Number(node.dataset.index));
      if (node.dataset.queryField === "query_variants") openQueriesPopup(node);
      else closeQueriesPopup();
    });
    if (node.dataset.queryField === "canonical") {
      fitTermBox(node);
      requestAnimationFrame(() => fitTermBox(node));
      node.addEventListener("input", () => fitTermBox(node));
    }
  });
  bindHelp(view);
  view.querySelectorAll("th[data-sort]").forEach((header) => {
    header.onclick = (event) => {
      if (event.target.closest(".q")) return;
      const field = header.dataset.sort;
      if (queriesSort.field === field) queriesSort.dir *= -1;
      else queriesSort = {field, dir: 1};
      queries(view);
    };
  });
  view.querySelector("#loadQueries").onclick = async () => {
    const result = await post({action: "query_load"}, false);
    if (!result || result.happened) return;
    queriesDraft = (result.entries || []).map((row) => ({
      canonical: row.canonical || "",
      abbr: [...(row.abbr || [])],
      variants: [...(row.variants || [])],
      query_variants: [...(row.query_variants || [])],
      status: row.status || "proposed",
    }));
    queriesLoadNote = result.message || `Из P7 загружено записей: ${result.loaded || 0}. Всего в списке: ${result.total || 0}. Сохраните список после проверки.`;
    dirty = true;
    queries(view);
  };
  view.querySelector("#approveQueries").onclick = () => setQueriesStatus("approved", view, visible);
  view.querySelector("#cancelQueries").onclick = () => setQueriesStatus("proposed", view, visible);
  view.querySelector("#deleteQueries").onclick = () => {
    if (!queriesDraft.length) return;
    if (!confirm("Будут удалены все записи вариантов запросов на этом экране. Глоссарий не изменится. Чтобы удаление попало в файл, после этого нажмите «Сохранить варианты». Продолжить?")) return;
    queriesDraft = [];
    dirty = true;
    queries(view);
  };
  view.querySelector("#addQuery").onclick = () => {
    queriesDraft.push({canonical: "", abbr: [], variants: [], query_variants: [], status: "proposed"});
    dirty = true;
    queries(view);
  };
  view.querySelector("#saveQueries").onclick = async () => {
    const entries = queriesDraft.filter((row) => String(row.canonical || "").trim());
    const result = await post({action: "query_save", entries}, false);
    if (result && result.ok) {
      queriesDraft = null;
      queriesLoadNote = result.message || "Варианты запросов сохранены.";
      dirty = false;
      await reload();
      queriesLoadNote = result.message || "Варианты запросов сохранены.";
      queries(document.getElementById("view"));
    }
  };
  view.querySelectorAll("[data-query-delete]").forEach((button) => {
    button.onclick = () => {
      const index = Number(button.dataset.queryDelete);
      queriesDraft.splice(index, 1);
      dirty = true;
      queries(view);
    };
  });
}

function queriesRow(index, place) {
  const row = queriesDraft[index];
  const status = row.status || "proposed";
  const statusOptions = GLOSSARY_STATUSES.map(([value, label]) => `<option value="${value}"${status === value ? " selected" : ""}>${label}</option>`).join("");
  return `<tr data-row="${index}" class="${queriesCurrent === index ? "current" : ""}">
    <td class="glossary-num">${place + 1}</td>
    <td class="glossary-term"><textarea data-query-field="canonical" data-index="${index}" rows="1">${escapeHtml(row.canonical || "")}</textarea></td>
    <td><input data-query-field="query_variants" data-index="${index}" readonly value="${escapeHtml((row.query_variants || []).join(", "))}"></td>
    <td><select data-query-field="status" data-index="${index}">${statusOptions}</select></td>
    <td class="glossary-delete-cell"><button type="button" class="glossary-delete" data-query-delete="${index}" aria-label="Удалить" title="Удалить">×</button></td>
  </tr>`;
}

function queriesFieldValue(row, field) {
  if (field === "query_variants") return (row.query_variants || []).join(", ");
  if (field === "status") return (GLOSSARY_STATUSES.find(([value]) => value === (row.status || "proposed")) || ["", ""])[1];
  return String(row[field] || "");
}

function queriesOrder() {
  return queriesDraft.map((_, index) => index).sort((left, right) => {
    const compared = queriesFieldValue(queriesDraft[left], queriesSort.field)
      .localeCompare(queriesFieldValue(queriesDraft[right], queriesSort.field), "ru", {sensitivity: "base", numeric: true});
    return compared ? compared * queriesSort.dir : left - right;
  });
}

function queriesSortMark(field) {
  if (queriesSort.field !== field) return "";
  return queriesSort.dir > 0 ? " ↑" : " ↓";
}

function markQueriesRow(view, index) {
  queriesCurrent = index;
  view.querySelectorAll(".queries-table tbody tr").forEach((row) => {
    row.classList.toggle("current", Number(row.dataset.row) === index);
  });
}

function openQueriesPopup(input) {
  closeQueriesPopup();
  const box = document.createElement("div");
  box.className = "glossary-popup";
  box.innerHTML = `<textarea>${escapeHtml(input.value)}</textarea>`;
  document.body.appendChild(box);
  const area = box.querySelector("textarea");
  const rect = input.getBoundingClientRect();
  const width = Math.min(420, window.innerWidth - 24);
  box.style.width = `${width}px`;
  box.style.left = `${Math.max(12, Math.min(rect.left, window.innerWidth - width - 12))}px`;
  box.style.top = `${Math.min(rect.bottom + 6, window.innerHeight - 180)}px`;
  area.value = input.value;
  area.focus();
  area.oninput = () => {
    input.value = area.value;
    const row = queriesDraft[Number(input.dataset.index)];
    row.query_variants = splitList(area.value);
    dirty = true;
  };
  queriesPopup = {box, input};
}

function closeQueriesPopup() {
  if (!queriesPopup) return;
  queriesPopup.box.remove();
  queriesPopup = null;
}

function setQueriesStatus(status, view, indexes) {
  (indexes || queriesDraft.map((_, index) => index)).forEach((index) => { queriesDraft[index].status = status; });
  dirty = true;
  queries(view);
}

function promptSettings(promptId, budget) {
  const common = [null];
  const rows = [
    {id: "dailyLimit", key: "daily_limit_rub", label: "Суточный предел", help: "prompt_daily", prompts: common, value: budget.limit || 1000},
    {id: "modelTimeout", key: "timeout_s", label: "Ожидание, с", help: "prompt_timeout", prompts: common, value: budget.timeout_s || 60, min: 30, max: 600},
    {id: "maxTokens", key: "max_tokens", label: "Предел ответа", help: "prompt_max_tokens", prompts: common, value: budget.max_tokens || 12000},
    {id: "inputChars", key: "input_chars", label: "Предел входа", help: "prompt_input", prompts: common, value: budget.input_chars || 30000},
    {id: "partChars", key: "part_chars", label: "Размер части", help: "prompt_part", prompts: ["P1", "P2", "P3", "P4"], value: budget.part_chars || 6000},
    {id: "contextBytes", key: "context_bytes", label: "Окно контекста", help: "prompt_context", prompts: ["P6", "P7"], value: budget.context_bytes || 400},
    {id: "pairBatch", key: "pair_batch", label: "Пачка пар", help: "prompt_pairs", prompts: ["P5", "P6"], value: budget.pair_batch || 12},
    {id: "termBatch", key: "term_batch", label: "Пачка терминов", help: "prompt_terms", prompts: ["P7"], value: budget.term_batch || 8},
    {id: "variantChars", key: "variant_chars", label: "Длина варианта", help: "prompt_variant_chars", prompts: ["P7"], value: budget.variant_chars || 80},
    {id: "variantCount", key: "variant_count", label: "Число вариантов", help: "prompt_variant_count", prompts: ["P7"], value: budget.variant_count || 5},
  ];
  return rows.filter((row) => row.prompts.includes(null) || row.prompts.includes(promptId));
}

function prompts(view) {
  const rows = state.prompts || [];
  const current = rows.find((row) => row.id === currentPrompt) || rows[0];
  const budget = state.budget || {};
  const settings = current ? promptSettings(current.id, budget) : [];
  const settingRows = settings.map((row) => {
    const bounds = `${row.min ? ` min="${row.min}"` : ""}${row.max ? ` max="${row.max}"` : ""}`;
    return `<label>${escapeHtml(row.label)}<input id="${row.id}" type="number" value="${row.value}"${bounds}>${helpMark(row.help)}</label>`;
  }).join("");
  const list = rows.map((row) => `<button data-prompt="${row.id}"${current && row.id === current.id ? ' class="current"' : ""}>${row.id} · ${escapeHtml(row.title)} · ${row.level}${row.changed ? " · изменён" : ""}</button>`).join("");
  view.innerHTML = `<div class="split"><div>${list}</div><div class="card">
    <p>Модель: ${escapeHtml(budget.model || "")}. Температура: ${budget.temperature}. Ключ доступа не показывается.</p>
    <p>Предел за сутки: ${budget.limit} ₽. Расход сегодня: ${budget.spent} ₽. Остаток: ${budget.left} ₽.</p>
    <div class="prompt-settings">${settingRows}<p class="field-actions"><button id="saveLimit">Сохранить настройки</button></p></div>
    <p>План частей без запуска модели: ${Object.entries(state.parts_summary || {}).map(([id, row]) => `${id}: ${row.parts} частей, ${row.chars} знаков, оценка ${row.rub} ₽`).join("; ") || "плана ещё нет"}.</p>
    <p>Части текущего промпта:</p>
    <div id="partList">${((state.parts || {})[currentPrompt] || []).map((row) => `<p>${row.part_id} · ${row.status || "planned"} · ${row.chars || 0} знаков <button data-part="${row.part_id}">Показать запрос части</button> <button data-retry="${row.part_id}">Повторить часть</button></p>`).join("") || "<p>Для этого промпта части появятся после предыдущего шага.</p>"}</div>
    ${current ? `<p>${current.id} · ${escapeHtml(current.title)} · уровень ${escapeHtml(current.level)}</p>
    ${current.answer_format ? "" : "<p class='warn'>Формат ответа убран. Ответ может не пройти проверку.</p>"}
    <p class="field-actions">Текст промпта${helpMark("prompts_text")}</p>
    <textarea id="promptText" class="edit">${escapeHtml(current.text)}</textarea>
    <p class="field-actions"><label>Уровень <select id="promptLevel"><option value="base">общий</option><option value="domain">предметная область</option><option value="document">документ</option></select></label>${helpMark("prompt_level")}</p>
    <p class="field-actions prompt-actions"><button class="primary" id="savePrompt">Сохранить</button> <button id="restorePrompt">Вернуть исходный</button> <button id="previewPrompt">Показать запрос</button>${helpMark("prompts_text")} <button id="trialPrompt">Пробный запуск</button> <button id="runPrompt">Получить предложения</button>${helpMark("prompts_paid")}</p>
    <pre id="promptOut"></pre>` : "<p>Промптов нет.</p>"}
  </div></div>`;
  view.querySelectorAll("[data-prompt]").forEach((button) => {
    button.onclick = () => { currentPrompt = button.dataset.prompt; prompts(view); };
  });
  if (!current) return;
  view.querySelector("#promptLevel").value = current.level === "supply" ? "document" : current.level;
  view.querySelector("#promptText").oninput = () => { dirty = true; };
  view.querySelector("#saveLimit").onclick = () => {
    const payload = {};
    settings.forEach((row) => { payload[row.key] = Number(view.querySelector("#" + row.id).value); });
    post({action: "budget_save", settings: payload});
  };
  view.querySelector("#savePrompt").onclick = async () => {
    await post({action: "prompt_save", id: current.id, text: view.querySelector("#promptText").value, level: view.querySelector("#promptLevel").value});
    dirty = false;
  };
  view.querySelector("#restorePrompt").onclick = () => post({action: "prompt_restore", id: current.id});
  view.querySelector("#previewPrompt").onclick = async () => {
    const first = (((state.parts || {})[current.id] || [])[0] || {}).part_id || "";
    const result = await post({action: "prompt_preview", id: current.id, part: first}, false);
    view.querySelector("#promptOut").textContent = result.text || "";
  };
  view.querySelectorAll("[data-part]").forEach((button) => {
    button.onclick = async () => {
      const result = await post({action: "prompt_preview", id: current.id, part: button.dataset.part}, false);
      view.querySelector("#promptOut").textContent = result.text || "";
    };
  });
  view.querySelectorAll("[data-retry]").forEach((button) => {
    button.onclick = () => runPaid(current.id, false, button.dataset.retry);
  });
  view.querySelector("#trialPrompt").onclick = () => runPaid(current.id, true);
  view.querySelector("#runPrompt").onclick = () => runPaid(current.id, false);
  bindHelp(view);
}

async function runPaid(promptId, trial, partId) {
  const budget = state.budget || {};
  const ok = confirm(`Текст документа будет передан поставщику модели. Предел ${budget.left} ₽. Продолжить?`);
  if (!ok) return;
  await startRun({action: "propose", id: promptId, part: partId || "", confirm: true, trial, limit: budget.left});
}

async function clearBuild() {
  const ok = confirm("Будут удалены внутреннее представление сборки, решения, правки, предложения ИИ и история работы. Исходный файл и настройки документа останутся. Продолжить?");
  if (!ok) return;
  await post({action: "clear_build", confirm: true});
}

async function runAllPrompts() {
  const budget = state.budget || {};
  const ok = confirm(`Текст документа будет передан поставщику модели. Промпты P1, P2, P3, P4, P5, P6 и P7 запустятся по очереди. Предел ${budget.left} ₽. Продолжить?`);
  if (!ok) return;
  await startRun({action: "propose", confirm: true, trial: false, limit: budget.left});
}

async function startRun(payload) {
  const data = await post(payload, false);
  if (!data || data.happened) return;
  runMinimized = false;
  drawRun(data.progress || {status: "running", message: "Запуск начат."});
  watchRun();
}

function toggleRunPanel() {
  runMinimized = !runMinimized;
  drawRun((state && state.progress) || {});
}

async function closeRunPanel() {
  const status = ((state && state.progress) || {}).status || "idle";
  if (status === "running") return;
  const result = await post({action: "progress_dismiss"});
  if (result && result.happened) return;
  runMinimized = false;
}

function watchRun() {
  if (runTimer) return;
  const tick = async () => {
    try {
      const progress = await (await fetch("/api/progress")).json();
      if (state) state.progress = progress;
      drawRun(progress);
      if (progress.status === "running") {
        runTimer = setTimeout(tick, 400);
        return;
      }
      runTimer = null;
      await reload();
    } catch (err) {
      runTimer = null;
      showError({happened: "Не удалось получить ход запуска.", where: "форма", action: "обновить страницу"});
    }
  };
  runTimer = setTimeout(tick, 200);
}

function drawRun(progress) {
  const panel = document.getElementById("runPanel");
  if (!panel) return;
  const status = (progress && progress.status) || "idle";
  const onRunScreen = screen === "overview" || screen === "prompts";
  panel.hidden = status === "idle" || (!onRunScreen && status !== "running");
  panel.classList.toggle("minimized", runMinimized);
  const minButton = document.getElementById("runMin");
  const closeButton = document.getElementById("runClose");
  if (minButton) minButton.textContent = runMinimized ? "Развернуть" : "Свернуть";
  if (closeButton) closeButton.hidden = status === "running";
  if (panel.hidden) return;
  const total = Number(progress.total || 0);
  const stage = Number(progress.stage || 0);
  const percent = Number(progress.percent || 0);
  const titles = {running: "Идёт запуск", done: "Запуск завершён", error: "Запуск завершён с ошибкой", idle: ""};
  document.getElementById("runTitle").textContent = titles[status] || status;
  document.getElementById("runStage").textContent = total
    ? `Промпт: ${progress.prompt || "—"}. Этап ${stage} из ${total}. Выполнено ${percent}%.`
    : "";
  document.getElementById("runBar").style.width = `${Math.max(0, Math.min(100, percent))}%`;
  document.getElementById("runMessage").textContent = (progress.waiting ? "∞ " : "") + (progress.message || "");
  document.getElementById("runDone").innerHTML = (progress.done || []).map((line) => `<li>${escapeHtml(line)}</li>`).join("");
  const reports = progress.reports || [];
  document.getElementById("runReport").innerHTML = reports.length
    ? `<table><thead><tr><th>Промпт</th><th>Код</th><th>Завершение</th><th>Принято</th><th>Отклонено</th><th>Расход, ₽</th><th>Итог</th></tr></thead><tbody>${
        reports.map((row) => `<tr><td>${escapeHtml(row.prompt || "")}</td><td>${escapeHtml(row.http_status ?? "")}</td><td>${escapeHtml(row.finish_reason || "")}</td><td>${row.accepted ?? 0}</td><td>${row.rejected ?? 0}</td><td>${row.rub ?? ""}</td><td>${escapeHtml(row.error || row.message || "готово")}</td></tr>`).join("")
      }</tbody></table>`
    : "";
  const err = document.getElementById("runError");
  if (progress.error) {
    err.hidden = false;
    err.textContent = `${progress.error.happened || "Ошибка"} Где: ${progress.error.where || ""}. Что сделать: ${progress.error.action || ""}`;
  } else {
    err.hidden = true;
    err.textContent = "";
  }
}

function text(view) {
  const rows = (state.cleaned || []).map((row) => {
    const before = row.text_before || "";
    const after = row.text || "";
    const reason = (row.changes || []).map((change) => change.rule).join(", ") || "без изменений";
    const marked = markChanges(before, after);
    return `<tr><td>${row.id}</td><td>${escapeHtml(kindLabel(row))}</td><td>${marked.before}</td><td class="after" data-id="${escapeHtml(row.id)}" data-text="${escapeHtml(after)}">${marked.after}</td><td>${escapeHtml(reason)}</td></tr>`;
  }).join("");
  view.innerHTML = `<p class="field-actions"><button id="toTop">На верх</button>${helpMark("text_top")}</p>
    <table><thead><tr><th>Абзац</th><th>Вид</th><th>Было</th><th>Стало ${helpMark("text_after")}</th><th>Причина</th></tr></thead><tbody>${rows}</tbody></table>
    <button class="to-top" id="toTopFloat">На верх</button>`;
  const goTop = () => window.scrollTo({top: 0, behavior: "smooth"});
  view.querySelector("#toTop").onclick = goTop;
  view.querySelector("#toTopFloat").onclick = goTop;
  view.querySelectorAll("td.after").forEach((cell) => {
    cell.ondblclick = () => openEditor(cell.dataset.id, cell.dataset.text);
  });
}

function openEditor(paragraph, value) {
  editorParagraph = paragraph;
  document.getElementById("editorText").value = value || "";
  document.getElementById("editor").hidden = false;
  document.getElementById("editorText").focus();
}

function closeEditor() {
  document.getElementById("editor").hidden = true;
  editorParagraph = "";
}

async function saveEditor() {
  if (!editorParagraph) return;
  const value = document.getElementById("editorText").value;
  const result = await post({action: "text_edit", id: editorParagraph, value});
  if (result && result.ok) closeEditor();
}

function kindLabel(row) {
  if (row.kind === "step") return row.step_letter ? `шаг ${row.step_letter}` : "шаг";
  if (row.kind === "list_item") return "список";
  if (row.kind === "heading") return "заголовок";
  if (row.kind === "item") return "пункт";
  if (row.kind === "lead_in") return "вводная";
  return "текст";
}

function markChanges(before, after) {
  const left = before.split(/(\s+)/);
  const right = after.split(/(\s+)/);
  const table = lcs(left, right);
  let i = left.length;
  let j = right.length;
  const beforeHtml = [];
  const afterHtml = [];
  while (i > 0 || j > 0) {
    if (i > 0 && j > 0 && left[i - 1] === right[j - 1]) {
      beforeHtml.push(escapeHtml(left[i - 1]));
      afterHtml.push(escapeHtml(right[j - 1]));
      i -= 1;
      j -= 1;
    } else if (j > 0 && (i === 0 || table[i][j - 1] >= table[i - 1][j])) {
      afterHtml.push(`<ins>${escapeHtml(right[j - 1])}</ins>`);
      j -= 1;
    } else {
      beforeHtml.push(`<del>${escapeHtml(left[i - 1])}</del>`);
      i -= 1;
    }
  }
  return {before: beforeHtml.reverse().join(""), after: afterHtml.reverse().join("")};
}

function lcs(left, right) {
  const table = Array.from({length: left.length + 1}, () => Array(right.length + 1).fill(0));
  for (let i = 1; i <= left.length; i += 1) {
    for (let j = 1; j <= right.length; j += 1) {
      table[i][j] = left[i - 1] === right[j - 1]
        ? table[i - 1][j - 1] + 1
        : Math.max(table[i - 1][j], table[i][j - 1]);
    }
  }
  return table;
}

function chunking(view) {
  const cfg = state.chunking;
  view.innerHTML = `<div class="panel">
    <label>Способ ${helpMark("mode")}
      <select id="mode"><option value="sections">по разделам</option><option value="continuous">сплошной текст</option></select></label>
    <label>Размер ${helpMark("size")}<input id="size" type="number" value="${cfg.size}"></label>
    <label id="overlapField">Перекрытие ${helpMark("overlap")}<input id="overlap" type="number" value="${cfg.overlap}"></label>
    <p class="field-actions"><button id="calc">Рассчитать</button> <button class="primary" id="apply">Применить</button>${helpMark("chunking_actions")}</p>
    <div id="calcOut"></div>
  </div>`;
  view.querySelector("#mode").value = cfg.mode;
  const syncOverlap = () => {
    const sections = view.querySelector("#mode").value === "sections";
    const field = view.querySelector("#overlapField");
    const input = view.querySelector("#overlap");
    field.hidden = sections;
    if (sections) input.value = "0";
    else if (Number(input.value) === 0) input.value = "100";
  };
  view.querySelector("#mode").onchange = syncOverlap;
  syncOverlap();
  bindHelp(view);
  view.querySelector("#calc").onclick = async () => {
    const size = Number(view.querySelector("#size").value);
    const overlap = view.querySelector("#mode").value === "sections" ? 0 : Number(view.querySelector("#overlap").value);
    if (overlap > size / 2) {
      showError({happened: `Перекрытие ${overlap} больше половины размера ${size}.`, where: "перекрытие", action: `указать не более ${Math.floor(size / 2)}`});
      return;
    }
    const result = await post({action: "trial", size, overlap}, false);
    view.querySelector("#calcOut").textContent = `Чанков: ${result.chunks}, средняя длина: ${result.avg}, самый длинный: ${result.max}, разрывов слов: ${result.word_breaks}`;
  };
  view.querySelector("#apply").onclick = () => post({
    action: "chunking_apply",
    settings: {
      mode: view.querySelector("#mode").value,
      size: Number(view.querySelector("#size").value),
      overlap: view.querySelector("#mode").value === "sections" ? 0 : Number(view.querySelector("#overlap").value),
    },
  });
}

function chunks(view) {
  const chunk = state.chunks[currentChunk] || state.chunks[0];
  if (!chunk) { view.innerHTML = "<p>Чанков нет. Сначала выполните сборку.</p>"; return; }
  currentChunk = chunk.position;
  const previous = view.querySelector(".chunk-nums");
  const scrollTop = previous ? previous.scrollTop : 0;
  const list = state.chunks.map((row) => `<button data-pos="${row.position}" class="${row.position === currentChunk ? "current" : ""}">${chunkLabel(row)}</button>`).join("");
  const related = relatedChunks(chunk).map((row) => `<button data-pos="${row.position}" class="${row.position === currentChunk ? "current" : ""}">${row.position}</button>`).join("");
  const links = state.links.filter((row) => row.position === chunk.position).map((row) => `<li>${row.kind === "external" ? "Внешняя" : "Раздел"}: ${escapeHtml(row.label || row.target)}${row.confirmed === false ? " · Не подтверждена" : ""}</li>`).join("");
  view.innerHTML = `<div class="split"><div class="chunk-nums">${list}${helpMark("chunks_list")}</div><div class="card">
    <p class="field-actions">Чанк ${chunk.position}. Нумерация с нуля.</p>
    <p class="field-actions">Связанные чанки${helpMark("chunks_related")}</p>
    <div class="chunk-related">${related}</div>
    <pre>${escapeHtml(chunk.text)}</pre>
    <p>Абзацы: ${escapeHtml(((chunk.metadata || {}).source_ids) || "")}</p>
    <ul>${links}</ul>
    <pre>${escapeHtml(JSON.stringify(chunk.metadata || {}, null, 2))}</pre>
  </div></div>`;
  const menu = view.querySelector(".chunk-nums");
  menu.scrollTop = scrollTop;
  const current = menu.querySelector("button.current");
  if (current) {
    const top = current.offsetTop;
    const bottom = top + current.offsetHeight;
    if (top < menu.scrollTop || bottom > menu.scrollTop + menu.clientHeight) {
      current.scrollIntoView({block: "nearest"});
    }
  }
  view.querySelectorAll("[data-pos]").forEach((button) => {
    button.onclick = () => { currentChunk = Number(button.dataset.pos); chunks(view); };
  });
  bindHelp(view);
}

function chunkLabel(chunk) {
  const meta = chunk.metadata || {};
  let sections = [];
  try { sections = JSON.parse(meta.sections || "[]"); } catch (error) { sections = []; }
  const label = sections.length ? sections.join(", ") : (meta.section || "");
  return label ? `${chunk.position} · ${label}` : String(chunk.position);
}

function chunkIds(chunk) {
  const raw = (chunk.metadata || {}).section_chunk_ids || "[]";
  try {
    const ids = typeof raw === "string" ? JSON.parse(raw) : raw;
    return ids || [];
  } catch {
    return [];
  }
}

function relatedChunks(chunk) {
  const ids = new Set(chunkIds(chunk));
  if (ids.size) return state.chunks.filter((row) => ids.has(row.chunk_id));
  const section = (chunk.metadata || {}).section || "";
  if (!section) return [chunk];
  return state.chunks.filter((row) => ((row.metadata || {}).section || "") === section);
}

function files(view) {
  view.innerHTML = `<div class="panel"><p class="field-actions">Файлы сборки${helpMark("files_list")}</p>${(state.files || []).map((name) => `<p><button data-file="${name}">${name}</button></p>`).join("")}<pre id="file"></pre></div>`;
  view.querySelectorAll("[data-file]").forEach((button) => {
    button.onclick = async () => {
      view.querySelector("#file").textContent = await (await fetch("/api/file?name=" + encodeURIComponent(button.dataset.file))).text();
    };
  });
}

function stats(view) {
  const lengths = state.chunks.map((row) => row.text.length);
  const avg = lengths.length ? Math.round(lengths.reduce((a, b) => a + b, 0) / lengths.length) : 0;
  const log = (state.log || []).map((row) => `<tr><td>${row.time}</td><td>${row.step}</td><td>${row.level}</td><td>${escapeHtml(row.reason)}</td></tr>`).join("");
  view.innerHTML = `<div class="panel"><p>Чанков: ${lengths.length}. Средняя длина: ${avg}. Открытых вопросов: ${state.open_questions}.</p></div>
    <table><thead><tr><th>Время</th><th>Шаг</th><th>Уровень</th><th>Причина ${helpMark("stats_log")}</th></tr></thead><tbody>${log}</tbody></table>`;
}

async function post(payload, refresh = true) {
  try {
    const response = await fetch("/api/" + (payload.action === "trial" ? "trial" : "action"), {
      method: "POST",
      headers: {"Content-Type": "application/json", "X-CSRF-Token": state.csrf},
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) { showError(data); return data; }
    if (refresh) await reload();
    return data;
  } catch (err) {
    const data = {happened: "Запрос не выполнен.", where: "форма", action: "проверить, что утилита запущена, и повторить"};
    showError(data);
    return data;
  }
}

function showError(data) {
  const box = document.getElementById("error");
  box.hidden = false;
  box.textContent = `${data.happened || "Ошибка"} Где: ${data.where || ""}. Что сделать: ${data.action || ""}`;
}

async function runBuild() {
  const data = await post({action: "build"}, false);
  if (!data || data.happened) {
    lastBuild = {ok: false, text: `Сборка не выполнена. ${data.happened || "Ошибка"} Где: ${data.where || "сборка"}. Что сделать: ${data.action || "исправить и собрать снова"}`};
    await reload();
    drawStatus();
    return;
  }
  lastBuild = {ok: true, text: `Сборка выполнена. Чанков: ${data.chunks}. Ссылок: ${data.links}. Открытых вопросов: ${data.open_questions}.`};
  await reload();
  drawStatus();
}

function drawStatus() {
  const box = document.getElementById("status");
  if (!box) return;
  if (state && state.needs_rebuild) {
    box.className = "status status-need";
    box.textContent = "Требуется сборка.";
    return;
  }
  if (lastBuild && !lastBuild.ok) {
    box.className = "status status-bad";
    box.textContent = lastBuild.text;
    return;
  }
  if (state && state.open_questions) {
    box.className = "status status-need";
    box.textContent = `Открытых вопросов: ${state.open_questions}.`;
    return;
  }
  if (lastBuild && lastBuild.ok) {
    box.className = "status status-ok";
    box.textContent = lastBuild.text;
    return;
  }
  box.className = "status status-ok";
  box.textContent = "Сборка актуальна.";
}

function helpItems(value) {
  if (Array.isArray(value)) return value.map((item) => String(item || "").trim()).filter(Boolean);
  const text = String(value || "").trim();
  return text ? [text] : [];
}

function fillTip(value) {
  const box = document.getElementById("tipText");
  box.replaceChildren(...helpItems(value).map((item) => {
    const paragraph = document.createElement("p");
    paragraph.textContent = item;
    return paragraph;
  }));
}

function placeTip(tip, anchor) {
  const gap = 8;
  tip.classList.remove("wrap");
  tip.style.width = "max-content";
  tip.hidden = false;
  const limit = window.innerWidth - gap * 2;
  if (tip.scrollWidth > limit) {
    tip.classList.add("wrap");
    tip.style.width = limit + "px";
  } else {
    tip.style.width = tip.scrollWidth + "px";
  }
  const rect = anchor.getBoundingClientRect();
  const box = tip.getBoundingClientRect();
  let left = rect.left;
  let top = rect.bottom + 6;
  if (left + box.width > window.innerWidth - gap) left = window.innerWidth - box.width - gap;
  if (left < gap) left = gap;
  if (top + box.height > window.innerHeight - gap) top = rect.top - box.height - 6;
  if (top < gap) top = gap;
  tip.style.left = left + "px";
  tip.style.top = top + "px";
}

function bindHelp(view) {
  view.querySelectorAll(".q").forEach((node) => {
    node.onclick = (event) => {
      event.preventDefault();
      event.stopPropagation();
      fillTip((help.fields || {})[node.dataset.help]);
      placeTip(document.getElementById("tip"), node);
    };
  });
}

function closeTip() {
  document.getElementById("tip").hidden = true;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

boot();
