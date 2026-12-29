const SCREENS = [
  ["overview", "Обзор"],
  ["rules", "Правила очистки"],
  ["decisions", "Решения"],
  ["glossary", "Глоссарий"],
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
let glossaryDraft = null;
let glossarySort = {field: "canonical", dir: 1};

async function boot() {
  help = await (await fetch("/api/help")).json();
  await reload();
  document.getElementById("tipClose").onclick = closeTip;
  document.getElementById("editorClose").onclick = closeEditor;
  document.getElementById("editorSave").onclick = saveEditor;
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
    overview, rules, decisions, glossary, text, chunking, chunks, files, stats, prompts,
  }[screen];
  view.innerHTML = "";
  draw(view);
  drawPageTop();
}

function overview(view) {
  const doc = state.document;
  const files = state.source_files || [];
  const options = files.map((name) => `<option value="${escapeHtml(name)}"${name === doc.source ? " selected" : ""}>${escapeHtml(name)}</option>`).join("");
  const finalYes = state.open_questions === 0 && state.final_manifest && state.final_manifest.final;
  const buildLine = `Финальная сборка: ${finalYes ? "ДА" : "НЕТ"}`;
  view.innerHTML = `
    <div class="card">
      <p><label>Исходный файл: <select id="source">${options || `<option value="">нет файлов .docx</option>`}</select></label></p>
      <p class="overview-actions">
        <button id="saveSource">Загрузить</button>
        <button class="primary" id="build">Собрать</button>
        <button id="buildAi">Собрать с ИИ</button>
        <button id="clearBuild">Удалить сборку</button>
      </p>
      <p class="overview-questions">
        <span>Открытых вопросов: <strong>${state.open_questions}</strong></span>
        <button id="first">К вопросам</button>
      </p>
      <p>${buildLine}</p>
      <p>Чанков: ${state.chunks.length}. Ссылок: ${state.links.length}.</p>
      <p>Список файлов .docx из папки проекта. Хеш: <span class="muted">${escapeHtml(doc.sha256 || "")}</span></p>
      <p>Профиль: ${escapeHtml(doc.profile || "")}. Вид разделов: ${escapeHtml(doc.section_style || "")}.</p>
      <p>Критичные слова: ${escapeHtml((doc.critical_words || []).join(", "))}</p>
      <p>Не изменять: ${escapeHtml((doc.protected || []).join(", "))}</p>
    </div>`;
  view.querySelector("#build").onclick = () => runBuild();
  view.querySelector("#buildAi").onclick = () => runAllPrompts();
  view.querySelector("#clearBuild").onclick = () => clearBuild();
  view.querySelector("#first").onclick = () => go("decisions");
  view.querySelector("#saveSource").onclick = () => post({action: "source", source: view.querySelector("#source").value});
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
  view.innerHTML = `<table><thead><tr><th>Вкл. <span class="q" data-help="enabled">?</span></th><th>Номер</th><th>Название</th><th>Уровень</th><th>Вид</th><th>Пример</th></tr></thead><tbody>${rows}</tbody></table>`;
  bindHelp(view);
  view.querySelectorAll("[data-rule]").forEach((button) => {
    button.onclick = () => post({
      action: "rule_toggle",
      id: button.dataset.rule,
      enabled: button.dataset.enabled !== "1",
    });
  });
}

function decisions(view) {
  const rows = (state.decisions || []).filter((row) => row.status !== "approved" && row.status !== "rejected");
  if (!rows.some((row) => row.id === currentDecision) && rows.length) currentDecision = rows[0].id;
  const list = rows.map((row) => `<button data-id="${row.id}">${row.id} · ${escapeHtml(row.target || "")} · ${row.status}</button>`).join("");
  const row = rows.find((item) => item.id === currentDecision) || rows[0];
  view.innerHTML = `<div class="split"><div>${list || "<p>Вопросов нет. Сначала выполните сборку.</p>"}</div><div class="card" id="card"></div></div>`;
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
    <p><label>Причина <span class="q" data-help="reason">?</span><input id="reason" value="${escapeHtml(row.reason || "")}"></label></p>
    <button class="primary" id="termYes">Верно</button>
    <button id="termOther">Другой раздел</button>
    <button id="termNo">Это не ссылка</button>
    <p id="otherBox" hidden>
      <label>Раздел <select id="otherSection">${sections.map((item) => `<option value="${escapeHtml(item.number)}">${escapeHtml(item.text)}</option>`).join("")}</select></label>
      <button class="primary" id="termOtherSave">Сохранить раздел</button>
    </p>
    <button id="skip">Пропустить</button>
    <button id="next">Следующий вопрос</button>` : `
    ${place.before ? `<p class="muted">До: ${escapeHtml(place.before)}</p>` : ""}
    <textarea id="edit" class="edit">${escapeHtml(row.value || place.text)}</textarea>
    ${place.after ? `<p class="muted">После: ${escapeHtml(place.after)}</p>` : ""}
    <p><label>Причина <span class="q" data-help="reason">?</span><input id="reason" value="${escapeHtml(row.reason || "")}"></label></p>
    <button id="keep">Оставить</button>
    <button class="primary" id="save">Сохранить</button>
    <button id="skip">Пропустить</button>
    <button id="next">Следующий вопрос</button>
    <button id="external">Внешняя ссылка</button>
    ${row.type === "title" ? `<button id="untitled">Без названия</button>` : ""}`}`;
  bindHelp(view);
  if (termLink) {
    view.querySelector("#termYes").onclick = () => post({action: "decision", id: row.id, answer: "option", value: "Верно", reason: view.querySelector("#reason").value, status: "approved"});
    view.querySelector("#termNo").onclick = () => post({action: "decision", id: row.id, answer: "option", value: "Это не ссылка", reason: view.querySelector("#reason").value, status: "approved"});
    view.querySelector("#termOther").onclick = () => { view.querySelector("#otherBox").hidden = false; };
    view.querySelector("#termOtherSave").onclick = () => post({action: "decision", id: row.id, answer: "custom", value: view.querySelector("#otherSection").value, reason: view.querySelector("#reason").value, status: "approved"});
  } else {
    view.querySelector("#edit").oninput = () => { dirty = true; };
    view.querySelector("#keep").onclick = async () => {
      await post({action: "decision", id: row.id, answer: "keep", value: place.text, reason: view.querySelector("#reason").value, status: "approved"});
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

function glossary(view) {
  const settings = state.glossary_settings || {};
  if (!glossaryDraft) glossaryDraft = (state.glossary || []).map((row) => ({...row}));
  const order = glossaryOrder();
  const rows = order.map((index, place) => {
    const row = glossaryDraft[index];
    return `<tr>
    <td class="glossary-num">${place + 1}</td>
    <td class="glossary-term"><textarea data-field="canonical" data-index="${index}" rows="1">${escapeHtml(row.canonical || "")}</textarea></td>
    <td><input data-field="type" data-index="${index}" value="${escapeHtml(row.type || "term")}"></td>
    <td><input data-field="node" data-index="${index}" value="${escapeHtml(row.node || "")}"></td>
    <td><input data-field="abbr" data-index="${index}" value="${escapeHtml((row.abbr || []).join(", "))}"></td>
    <td><input data-field="variants" data-index="${index}" value="${escapeHtml((row.variants || []).join(", "))}"></td>
    <td><select data-field="status" data-index="${index}">
      <option value="proposed"${(row.status || "proposed") === "proposed" ? " selected" : ""}>proposed</option>
      <option value="approved"${row.status === "approved" ? " selected" : ""}>approved</option>
      <option value="rejected"${row.status === "rejected" ? " selected" : ""}>rejected</option>
    </select></td>
    <td class="glossary-check"><input type="checkbox" data-field="replace_in_text" data-index="${index}" ${row.replace_in_text ? "checked" : ""}></td>
    <td><input data-field="do_not_merge" data-index="${index}" value="${escapeHtml((row.do_not_merge || []).join(", "))}"></td>
    <td class="glossary-delete-cell"><button type="button" class="glossary-delete" data-delete="${index}" aria-label="Удалить" title="Удалить">×</button></td>
  </tr>`;
  }).join("");
  view.innerHTML = `<div class="panel">
    <p><label><input type="checkbox" id="useGlossary" ${settings.use_glossary ? "checked" : ""}> Использовать глоссарий</label></p>
    <p><label><input type="checkbox" id="prepareFile" ${settings.prepare_file ? "checked" : ""}> Готовить файл глоссария</label></p>
    <p><label><input type="checkbox" id="expandAbbr" ${settings.expand_abbr ? "checked" : ""}> Раскрывать сокращения</label></p>
    <p><label><input type="checkbox" id="replaceSynonyms" ${settings.replace_synonyms ? "checked" : ""}> Приводить синонимы к основному термину</label></p>
    <p><label><input type="checkbox" id="addSection" ${settings.add_section ? "checked" : ""}> Добавить раздел в базу</label></p>
    <p><button id="saveGlossarySettings">Сохранить настройки</button></p>
    <p>Всего элементов: <strong id="glossaryCount">${glossaryDraft.length}</strong></p>
    <p><button id="addTerm">Добавить строку</button> <button id="approveAll">Утвердить все</button> <button id="cancelAll">Отменить все</button> <button id="deleteAll">Удалить всё</button> <button class="primary" id="saveGlossary">Сохранить глоссарий</button></p>
  </div>
  <table class="glossary-table"><colgroup><col class="col-num"><col class="col-term"><col class="col-type"><col class="col-node"><col class="col-abbr"><col class="col-variants"><col class="col-status"><col class="col-replace"><col class="col-merge"><col class="col-delete"></colgroup><thead><tr><th>№</th><th data-sort="canonical">Термин${sortMark("canonical")}</th><th data-sort="type">Тип${sortMark("type")} <span class="q" data-help="glossary_type">?</span></th><th data-sort="node">Узел${sortMark("node")} <span class="q" data-help="glossary_node">?</span></th><th data-sort="abbr">Сокращения${sortMark("abbr")}</th><th data-sort="variants">Варианты${sortMark("variants")}</th><th data-sort="status">Статус${sortMark("status")}</th><th data-sort="replace_in_text">Замена в тексте${sortMark("replace_in_text")}</th><th data-sort="do_not_merge">Не объединять${sortMark("do_not_merge")} <span class="q" data-help="glossary_merge">?</span></th><th></th></tr></thead><tbody>${rows || "<tr><td colspan='10'>Записей нет</td></tr>"}</tbody></table>`;
  view.querySelector("#saveGlossarySettings").onclick = () => post({
    action: "glossary_settings",
    settings: {
      use_glossary: view.querySelector("#useGlossary").checked,
      prepare_file: view.querySelector("#prepareFile").checked,
      expand_abbr: view.querySelector("#expandAbbr").checked,
      replace_synonyms: view.querySelector("#replaceSynonyms").checked,
      add_section: view.querySelector("#addSection").checked,
    },
  });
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
    if (node.dataset.field === "canonical") {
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
      if (glossarySort.field === field) glossarySort.dir *= -1;
      else glossarySort = {field, dir: 1};
      glossary(view);
    };
  });
  view.querySelector("#approveAll").onclick = () => setGlossaryStatus("approved", view);
  view.querySelector("#cancelAll").onclick = () => setGlossaryStatus("proposed", view);
  view.querySelector("#deleteAll").onclick = () => {
    if (!glossaryDraft.length) return;
    if (!confirm("Будут удалены все записи глоссария на этом экране. Чтобы удаление попало в файл, после этого нажмите «Сохранить глоссарий». Продолжить?")) return;
    glossaryDraft = [];
    dirty = true;
    glossary(view);
  };
  view.querySelector("#addTerm").onclick = () => {
    glossaryDraft.push({canonical: "", type: "term", node: "", abbr: [], variants: [], status: "proposed", replace_in_text: false, do_not_merge: []});
    dirty = true;
    glossary(view);
  };
  view.querySelector("#saveGlossary").onclick = async () => {
    const entries = glossaryDraft.filter((row) => String(row.canonical || "").trim());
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
}

function splitList(value) {
  return String(value || "").split(",").map((item) => item.trim()).filter(Boolean);
}

function glossaryFieldValue(row, field) {
  if (field === "abbr" || field === "variants" || field === "do_not_merge") return (row[field] || []).join(", ");
  if (field === "replace_in_text") return row.replace_in_text ? "1" : "0";
  return String(row[field] || "");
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

function setGlossaryStatus(status, view) {
  glossaryDraft.forEach((row) => { row.status = status; });
  dirty = true;
  glossary(view);
}

function fitTermBox(box) {
  box.style.height = "auto";
  box.style.height = `${box.scrollHeight + 2}px`;
}

function prompts(view) {
  const rows = state.prompts || [];
  const current = rows.find((row) => row.id === currentPrompt) || rows[0];
  const budget = state.budget || {};
  const list = rows.map((row) => `<button data-prompt="${row.id}">${row.id} · ${escapeHtml(row.title)} · ${row.level}${row.changed ? " · изменён" : ""}</button>`).join("");
  view.innerHTML = `<div class="split"><div>${list}</div><div class="card">
    <p>Модель: ${escapeHtml(budget.model || "")}. Температура: ${budget.temperature}. Ключ доступа не показывается.</p>
    <p>Предел за сутки: ${budget.limit} ₽. Расход сегодня: ${budget.spent} ₽. Остаток: ${budget.left} ₽.</p>
    <p><label>Суточный предел <input id="dailyLimit" type="number" value="${budget.limit || 1000}"></label> <button id="saveLimit">Сохранить предел</button></p>
    ${current ? `<p>${current.id} · ${escapeHtml(current.title)} · уровень ${escapeHtml(current.level)}</p>
    ${current.answer_format ? "" : "<p class='warn'>Формат ответа убран. Ответ может не пройти проверку.</p>"}
    <textarea id="promptText" class="edit">${escapeHtml(current.text)}</textarea>
    <p><label>Уровень <select id="promptLevel"><option value="base">общий</option><option value="domain">предметная область</option><option value="document">документ</option></select></label></p>
    <p><button class="primary" id="savePrompt">Сохранить</button> <button id="restorePrompt">Вернуть исходный</button> <button id="previewPrompt">Показать запрос</button></p>
    <p><button id="trialPrompt">Пробный запуск</button> <button id="runPrompt">Получить предложения</button></p>
    <pre id="promptOut"></pre>` : "<p>Промптов нет.</p>"}
  </div></div>`;
  view.querySelectorAll("[data-prompt]").forEach((button) => {
    button.onclick = () => { currentPrompt = button.dataset.prompt; prompts(view); };
  });
  if (!current) return;
  view.querySelector("#promptLevel").value = current.level === "supply" ? "document" : current.level;
  view.querySelector("#promptText").oninput = () => { dirty = true; };
  view.querySelector("#saveLimit").onclick = () => post({action: "budget_save", settings: {daily_limit_rub: Number(view.querySelector("#dailyLimit").value)}});
  view.querySelector("#savePrompt").onclick = async () => {
    await post({action: "prompt_save", id: current.id, text: view.querySelector("#promptText").value, level: view.querySelector("#promptLevel").value});
    dirty = false;
  };
  view.querySelector("#restorePrompt").onclick = () => post({action: "prompt_restore", id: current.id});
  view.querySelector("#previewPrompt").onclick = async () => {
    const result = await post({action: "prompt_preview", id: current.id}, false);
    view.querySelector("#promptOut").textContent = result.text || "";
  };
  view.querySelector("#trialPrompt").onclick = () => runPaid(current.id, true);
  view.querySelector("#runPrompt").onclick = () => runPaid(current.id, false);
}

async function runPaid(promptId, trial) {
  const budget = state.budget || {};
  const ok = confirm(`Текст документа будет передан поставщику модели. Предел ${budget.left} ₽. Продолжить?`);
  if (!ok) return;
  await startRun({action: "propose", id: promptId, confirm: true, trial, limit: budget.left});
}

async function clearBuild() {
  const ok = confirm("Будут удалены внутреннее представление сборки, решения, правки, предложения ИИ и история работы. Исходный файл и настройки документа останутся. Продолжить?");
  if (!ok) return;
  await post({action: "clear_build", confirm: true});
}

async function runAllPrompts() {
  const budget = state.budget || {};
  const ok = confirm(`Текст документа будет передан поставщику модели. Промпты P1, P2, P3 и P4 запустятся по очереди. Предел ${budget.left} ₽. Продолжить?`);
  if (!ok) return;
  await startRun({action: "propose", confirm: true, trial: false, limit: budget.left});
}

async function startRun(payload) {
  const data = await post(payload, false);
  if (!data || data.happened) return;
  drawRun(data.progress || {status: "running", message: "Запуск начат."});
  watchRun();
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
  document.getElementById("runMessage").textContent = progress.message || "";
  document.getElementById("runDone").innerHTML = (progress.done || []).map((line) => `<li>${escapeHtml(line)}</li>`).join("");
  const reports = progress.reports || [];
  document.getElementById("runReport").innerHTML = reports.length
    ? `<table><thead><tr><th>Промпт</th><th>Принято</th><th>Отклонено</th><th>Расход, ₽</th><th>Итог</th></tr></thead><tbody>${
        reports.map((row) => `<tr><td>${escapeHtml(row.prompt || "")}</td><td>${row.accepted ?? 0}</td><td>${row.rejected ?? 0}</td><td>${row.rub ?? ""}</td><td>${escapeHtml(row.error || "готово")}</td></tr>`).join("")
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
  view.innerHTML = `<p><button id="toTop">На верх</button></p>
    <table><thead><tr><th>Абзац</th><th>Вид</th><th>Было</th><th>Стало</th><th>Причина</th></tr></thead><tbody>${rows}</tbody></table>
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
    <label>Способ <span class="q" data-help="mode">?</span>
      <select id="mode"><option value="sections">по разделам</option><option value="continuous">сплошной текст</option></select></label>
    <label>Размер <span class="q" data-help="size">?</span><input id="size" type="number" value="${cfg.size}"></label>
    <label>Перекрытие <span class="q" data-help="overlap">?</span><input id="overlap" type="number" value="${cfg.overlap}"></label>
    <p><button id="calc">Рассчитать</button> <button class="primary" id="apply">Применить</button></p>
    <div id="calcOut"></div>
  </div>`;
  view.querySelector("#mode").value = cfg.mode;
  bindHelp(view);
  view.querySelector("#calc").onclick = async () => {
    const size = Number(view.querySelector("#size").value);
    const overlap = Number(view.querySelector("#overlap").value);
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
      overlap: Number(view.querySelector("#overlap").value),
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
  view.innerHTML = `<div class="split"><div class="chunk-nums">${list}</div><div class="card">
    <p>Чанк ${chunk.position}. Нумерация с нуля.</p>
    <p>Связанные чанки</p>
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
}

function chunkLabel(chunk) {
  const section = (chunk.metadata || {}).section || "";
  return section ? `${chunk.position} · ${section}` : String(chunk.position);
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
  view.innerHTML = `<div class="panel">${(state.files || []).map((name) => `<p><button data-file="${name}">${name}</button></p>`).join("")}<pre id="file"></pre></div>`;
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
    <table><thead><tr><th>Время</th><th>Шаг</th><th>Уровень</th><th>Причина</th></tr></thead><tbody>${log}</tbody></table>`;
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

function bindHelp(view) {
  view.querySelectorAll(".q").forEach((node) => {
    node.onclick = (event) => {
      event.stopPropagation();
      const tip = document.getElementById("tip");
      const rect = node.getBoundingClientRect();
      document.getElementById("tipText").textContent = help.fields[node.dataset.help] || "";
      tip.hidden = false;
      const width = 280;
      tip.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - width - 8)) + "px";
      tip.style.top = (rect.bottom + 6) + "px";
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
