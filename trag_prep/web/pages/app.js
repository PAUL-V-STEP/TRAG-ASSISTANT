const SCREENS = [
  ["overview", "Обзор"],
  ["rules", "Правила очистки"],
  ["decisions", "Решения"],
  ["text", "Текст"],
  ["chunking", "Настройка нарезки"],
  ["chunks", "Чанки"],
  ["files", "Файлы"],
  ["stats", "Статистика и журнал"],
];

let state = null;
let help = null;
let screen = "overview";
let dirty = false;
let currentDecision = null;
let currentChunk = 0;
let editorParagraph = "";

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
}

async function reload() {
  state = await (await fetch("/api/state")).json();
  const warn = document.getElementById("warn");
  warn.hidden = !state.brand_warning;
  warn.textContent = state.brand_warning || "";
  const stale = document.getElementById("stale");
  stale.hidden = !state.needs_rebuild;
  renderMenu();
  render();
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
  const view = document.getElementById("view");
  const draw = {
    overview, rules, decisions, text, chunking, chunks, files, stats,
  }[screen];
  view.innerHTML = "";
  draw(view);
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
  view.querySelector("#build").onclick = () => post({action: "build"});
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
  const rows = (state.decisions || []).filter((row) => row.type !== "title" && row.status !== "approved");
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
  view.querySelector("#card").innerHTML = `
    <p>${row.id} · ${escapeHtml(row.target || "")} · ${row.found_by} · ${row.status}</p>
    <p>${escapeHtml(step ? step.question : row.question)}</p>
    ${quotes}
    ${parts.length ? `<p class="muted">Склеенный текст</p>` : ""}
    ${step ? `<p>${escapeHtml(step.line)}</p>` : ""}
    ${place.before ? `<p class="muted">До: ${escapeHtml(place.before)}</p>` : ""}
    <textarea id="edit" class="edit">${escapeHtml(row.value || place.text)}</textarea>
    ${place.after ? `<p class="muted">После: ${escapeHtml(place.after)}</p>` : ""}
    <p><label>Причина <span class="q" data-help="reason">?</span><input id="reason" value="${escapeHtml(row.reason || "")}"></label></p>
    <button id="keep">Оставить</button>
    <button class="primary" id="save">Сохранить</button>
    <button id="skip">Пропустить</button>
    <button id="next">Следующий вопрос</button>
    <button id="external">Внешняя ссылка</button>`;
  bindHelp(view);
  view.querySelector("#edit").oninput = () => { dirty = true; };
  view.querySelector("#keep").onclick = async () => {
    await post({action: "decision", id: row.id, answer: "keep", value: place.text, reason: view.querySelector("#reason").value, status: "approved"});
    dirty = false;
  };
  view.querySelector("#save").onclick = async () => {
    await post({action: "decision", id: row.id, answer: "edit", value: view.querySelector("#edit").value, reason: view.querySelector("#reason").value, status: "approved"});
    dirty = false;
  };
  view.querySelector("#skip").onclick = () => post({action: "decision", id: row.id, answer: "defer", status: "deferred"});
  view.querySelector("#external").onclick = () => post({action: "decision", id: row.id, answer: "external", status: "approved"});
  view.querySelector("#next").onclick = () => {
    const index = rows.findIndex((item) => item.id === row.id);
    currentDecision = rows[(index + 1) % rows.length].id;
    decisions(view);
  };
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

function text(view) {
  const rows = (state.cleaned || []).map((row) => {
    const before = row.text_before || "";
    const after = row.text || "";
    const reason = (row.changes || []).map((change) => change.rule).join(", ") || "без изменений";
    const marked = markChanges(before, after);
    return `<tr><td>${row.id}</td><td>${escapeHtml(kindLabel(row))}</td><td>${marked.before}</td><td class="after" data-id="${escapeHtml(row.id)}" data-text="${escapeHtml(after)}">${marked.after}</td><td>${escapeHtml(reason)}</td></tr>`;
  }).join("");
  view.innerHTML = `<table><thead><tr><th>Абзац</th><th>Вид</th><th>Было</th><th>Стало</th><th>Причина</th></tr></thead><tbody>${rows}</tbody></table>`;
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
  const links = state.links.filter((row) => row.position === chunk.position).map((row) => `<li>${row.kind === "external" ? "Внешняя" : "Раздел"}: ${escapeHtml(row.label || row.target)}</li>`).join("");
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
  const response = await fetch("/api/" + (payload.action === "trial" ? "trial" : "action"), {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-CSRF-Token": state.csrf},
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok) { showError(data); return data; }
  if (refresh) await reload();
  return data;
}

function showError(data) {
  const box = document.getElementById("error");
  box.hidden = false;
  box.textContent = `${data.happened || "Ошибка"} Где: ${data.where || ""}. Что сделать: ${data.action || ""}`;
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
