"""Сверка слотов до и после правил лемматизации 1.4.12."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.normalization.canonicalizer import canonicalize, glossary_abbreviations
from assistant_api.normalization.glossary import load_glossary
from assistant_api.qa_layer.loader import load_qa_base, load_qa_tests
from assistant_api.settings import PROJECT_ROOT, load_settings

SLOTS = ("maintenance_level", "node", "part", "operation", "condition", "period")
MODES = (("без лемм", "off"), ("леммы без п. 8", "lemma"), ("п. 8", "v1"))
WATCH = {
    "t014", "c05a", "c05b", "t049", "d014", "h012", "h017",
    "h2-01", "h2-11", "h2-13", "h2-18", "h2-21",
}


def _questions() -> list[tuple[str, str, str]]:
    settings = load_settings()
    rows: list[tuple[str, str, str]] = []
    tests = load_qa_tests(settings.resolve_path("QA_TESTS_FILE")).get("tests") or []
    for item in tests:
        rows.append(("qa_tests", str(item["id"]), item["question"]))
    for name, path in (
        ("DEV", PROJECT_ROOT / "assistant_api" / "data" / "qa" / "qa_dev.yaml"),
        ("H1", settings.resolve_path("QA_HOLDOUT_FILE")),
        ("H2", settings.resolve_path("QA_HOLDOUT2_FILE")),
    ):
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        for item in data.get("questions") or []:
            rows.append((name, str(item["id"]), item["question"]))
    base = load_qa_base(settings.resolve_path("QA_BASE_FILE"))
    for item in base.get("records") or []:
        rows.append(("qa_base", str(item["id"]), item["question"]))
    return rows


def _slots(question: str, mode: str) -> dict:
    entities = canonicalize(question, lemma_mode=mode)["entities"]
    return {name: getattr(entities, name) for name in SLOTS}


def _false_level(question: str, level: str | None) -> bool:
    if not level:
        return False
    text = question.lower().replace("ё", "е")
    tokens = {
        token.strip(".,?!:;()«»\"")
        for token in text.replace("-", " ").split()
    }
    raw_tokens = {token.strip(".,?!:;()«»\"") for token in question.split()}
    if level == "СО":
        return "СО" not in raw_tokens and not any(
            marker in text for marker in ("сезон", "весен", "осен", "весн", "осенн")
        )
    if level == "ЕО":
        return "ео" not in tokens and not any(marker in text for marker in ("ежеднев", "ежесмен"))
    if level == "ТО-1":
        return not any(marker in text for marker in ("то-1", "то1", "то 1", "№ 1", "номер один", "перв"))
    return False


def _mentioned(question: str, value: str | None) -> bool:
    if not value:
        return False
    text = question.lower().replace("ё", "е")
    token = str(value).lower().replace("ё", "е")
    stem = token[:6] if len(token) >= 6 else token
    return stem in text


def _label(question: str, before: dict, after: dict) -> tuple[str, str]:
    if before == after:
        return "верно", "слоты не изменились"
    reasons: list[str] = []
    verdict = "верно"
    before_level = before.get("maintenance_level")
    after_level = after.get("maintenance_level")
    if _false_level(question, after_level):
        verdict = "ложно"
        reasons.append("остался или появился ложный уровень обслуживания")
    elif _false_level(question, before_level) and not after_level:
        reasons.append("снят ложный уровень обслуживания")
    elif before_level and not after_level:
        verdict = "ложно"
        reasons.append("снят уровень обслуживания, который следует из текста")
    elif after_level and after_level != before_level:
        reasons.append(f"уровень обслуживания стал {after_level}")
    for slot in ("node", "part", "operation", "condition", "period"):
        old = before.get(slot)
        new = after.get(slot)
        if old == new:
            continue
        if old and not new:
            if slot == "part" and old == "КОМ" and "КОМ" not in question:
                reasons.append("снята ложная деталь КОМ")
            elif _mentioned(question, old):
                verdict = "ложно"
                reasons.append(f"снят слот {slot}={old}, хотя текст вопроса его называет")
            else:
                reasons.append(f"снят слот {slot}={old}")
        elif new and not old:
            reasons.append(f"добавлен слот {slot}={new}")
        else:
            reasons.append(f"слот {slot}: {old} → {new}")
    if not reasons:
        reasons.append("изменение слотов согласуется с текстом вопроса")
    return verdict, "; ".join(reasons)


def main() -> int:
    rows = _questions()
    if len(rows) != 294:
        raise SystemExit(f"ожидалось 294 вопроса, получено {len(rows)}")
    lines = [
        f"# Сверка слотов {date.today().isoformat()}",
        "",
        "H1 и H2 включены только для контроля. Правила 5.6 п. 8 и глоссарий по ним не подбирались.",
        "",
        f"Вопросов: {len(rows)}.",
        "",
        "Аббревиатуры: " + ", ".join(glossary_abbreviations(load_glossary(load_settings()))),
        "",
    ]
    false_after = []
    unlabeled = 0
    changed = 0
    false_changes = []
    false_after_rules = []
    for source, qid, question in rows:
        states = {title: _slots(question, mode) for title, mode in MODES}
        lemma_label, lemma_reason = _label(question, states["без лемм"], states["леммы без п. 8"])
        rules_label, rules_reason = _label(question, states["леммы без п. 8"], states["п. 8"])
        if states["без лемм"] != states["леммы без п. 8"] or states["леммы без п. 8"] != states["п. 8"]:
            changed += 1
        if lemma_label not in {"верно", "ложно"} or rules_label not in {"верно", "ложно"}:
            unlabeled += 1
        if lemma_label == "ложно" or rules_label == "ложно":
            false_changes.append(qid)
        if rules_label == "ложно":
            false_after_rules.append(qid)
        label = "ложно" if "ложно" in {lemma_label, rules_label} else "верно"
        if _false_level(question, states["п. 8"].get("maintenance_level")):
            false_after.append(qid)
        lines.append(f"## `{qid}` ({source})")
        lines.append("")
        lines.append(f"Вопрос: {question}")
        lines.append("")
        for title, _mode in MODES:
            rendered = ", ".join(f"{key}={states[title][key] or '-'}" for key in SLOTS)
            lines.append(f"- {title}: {rendered}")
        lines.append(f"- Без лемм → леммы: {lemma_label}. {lemma_reason}")
        lines.append(f"- Леммы → п. 8: {rules_label}. {rules_reason}")
        lines.append(f"- Изменение: {label}.")
        lines.append("")
    watch_bad = [qid for qid in WATCH if qid in false_after]
    lines.extend(
        [
            "## Итог",
            "",
            f"- Изменившихся вопросов: {changed}",
            f"- Неразмеченных изменений: {unlabeled}",
            f"- Ложных уровней после п. 8: {len(false_after)}",
            f"- Вопросов с ложным изменением слотов: {len(false_changes)}",
            f"- Ложные изменения: {', '.join(false_changes) if false_changes else 'нет'}",
            f"- Ложных переходов леммы → п. 8: {len(false_after_rules)}",
            f"- Контрольные вопросы с ложным уровнем: {', '.join(watch_bad) if watch_bad else 'нет'}",
            "",
        ]
    )
    out = PROJECT_ROOT / "reports" / "qa" / f"slots_diff_{date.today().strftime('%Y%m%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)
    print(f"changed={changed} false_after={len(false_after)} watch_bad={watch_bad}")
    return 0 if not false_after and not unlabeled and not watch_bad else 2


if __name__ == "__main__":
    raise SystemExit(main())
