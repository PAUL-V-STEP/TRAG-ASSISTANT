"""Сверка слотов до и после правил лемматизации 1.4.12 и пересечения типов 1.4.19."""

from __future__ import annotations

import hashlib
import json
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
MODES = (("без лемм", "off"), ("леммы без п. 8", "lemma"), ("LEMMA_RULES_VERSION=2", "v2"))
REVIEW_FIELDS = (
    "set", "id", "question_sha256", "slot", "old_value", "new_value",
    "decision", "by", "date", "note", "lemma_rules_version", "glossary_sha256",
)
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


def file_sha256_lf(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def glossary_sha256(canonical: bytes, extra: bytes) -> str:
    """Хеш обоих файлов глоссария по 5.6 п. 9 (1.4.19)."""
    payload = json.dumps(
        {"glossary_canonical": file_sha256_lf(canonical), "glossary_extra": file_sha256_lf(extra)},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def glossary_files_sha256(canonical_path: Path, extra_path: Path) -> tuple[str, str, str]:
    if not canonical_path.is_file() or not extra_path.is_file():
        raise FileNotFoundError("файл глоссария отсутствует")
    canonical = canonical_path.read_bytes()
    extra = extra_path.read_bytes()
    return file_sha256_lf(canonical), file_sha256_lf(extra), glossary_sha256(canonical, extra)


def question_sha256(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()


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


def _ambiguous(question: str, before: dict, after: dict) -> list[str]:
    slots = []
    for slot in ("node", "part", "operation"):
        old = before.get(slot)
        new = after.get(slot)
        if old and new and old != new and _mentioned(question, old) and _mentioned(question, new):
            slots.append(slot)
    return slots


def load_reviews(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    if not isinstance(data, list):
        raise ValueError("файл подтверждений слотов должен быть списком")
    seen: set[tuple] = set()
    for item in data:
        if not isinstance(item, dict) or any(field not in item for field in REVIEW_FIELDS):
            raise ValueError("неполная запись подтверждения слотов")
        key = (item["set"], item["id"], item["slot"])
        if key in seen:
            raise ValueError("повторная запись подтверждения слотов")
        seen.add(key)
    return data


def review_accepts(question: str, source: str, qid: str, slot: str, before, after, glossary_hash: str, reviews: list[dict]) -> bool:
    for item in reviews:
        if item["decision"] != "confirmed":
            continue
        if (item["set"], str(item["id"]), item["slot"]) != (source, qid, slot):
            continue
        if item["question_sha256"] != question_sha256(question):
            continue
        if item["old_value"] != before or item["new_value"] != after:
            continue
        if str(item["lemma_rules_version"]) != "2" or item["glossary_sha256"] != glossary_hash:
            continue
        return True
    return False


def main() -> int:
    rows = _questions()
    if len(rows) != 294:
        raise SystemExit(f"ожидалось 294 вопроса, получено {len(rows)}")
    settings = load_settings()
    canon_hash, extra_hash, glossary_hash = glossary_files_sha256(
        settings.resolve_path("GLOSSARY_CANONICAL_FILE"),
        settings.resolve_path("GLOSSARY_EXTRA_FILE"),
    )
    review_path = settings.resolve_path("QA_SLOTS_REVIEW_FILE")
    reviews = load_reviews(review_path)
    review_hash = hashlib.sha256(review_path.read_bytes()).hexdigest() if review_path and review_path.is_file() else None
    lines = [
        f"# Сверка слотов {date.today().isoformat()}",
        "",
        "Третье состояние — `LEMMA_RULES_VERSION=2` (5.6 п. 8.1–8.4 и 8.6).",
        "H1 и H2 включены только для контроля. Правила 5.6 п. 8 и глоссарий по ним не подбирались.",
        "",
        f"Вопросов: {len(rows)}.",
        f"glossary_canonical: {canon_hash}",
        f"glossary_extra: {extra_hash}",
        f"glossary_sha256: {glossary_hash}",
        f"Подтверждений слотов: {len(reviews)}.",
        f"SHA-256 файла подтверждений: {review_hash or 'файла нет'}.",
        "",
        "Аббревиатуры: " + ", ".join(glossary_abbreviations(load_glossary(settings))),
        "",
    ]
    false_after = []
    unlabeled = 0
    changed = 0
    false_final = []
    false_intermediate = []
    applied = []
    drafts = []
    for source, qid, question in rows:
        states = {title: _slots(question, mode) for title, mode in MODES}
        lemma_label, lemma_reason = _label(question, states["без лемм"], states["леммы без п. 8"])
        final_label, final_reason = _label(question, states["без лемм"], states["LEMMA_RULES_VERSION=2"])
        ambiguous = _ambiguous(question, states["без лемм"], states["LEMMA_RULES_VERSION=2"])
        if ambiguous:
            confirmed = all(
                review_accepts(
                    question, source, qid, slot,
                    states["без лемм"].get(slot), states["LEMMA_RULES_VERSION=2"].get(slot),
                    glossary_hash, reviews,
                )
                for slot in ambiguous
            )
            mark = "неоднозначно, подтверждено" if confirmed else "неоднозначно"
            final_reason = f"{mark}: {final_reason}"
            if confirmed:
                applied.append(f"{source}:{qid}:{','.join(ambiguous)}")
            else:
                final_label = "ложно"
                for slot in ambiguous:
                    drafts.append(
                        {
                            "set": source,
                            "id": qid,
                            "question_sha256": question_sha256(question),
                            "slot": slot,
                            "old_value": states["без лемм"].get(slot),
                            "new_value": states["LEMMA_RULES_VERSION=2"].get(slot),
                            "decision": None,
                            "by": None,
                            "date": None,
                            "note": None,
                            "lemma_rules_version": "2",
                            "glossary_sha256": glossary_hash,
                        }
                    )
        if states["без лемм"] != states["леммы без п. 8"] or states["без лемм"] != states["LEMMA_RULES_VERSION=2"]:
            changed += 1
        if lemma_label not in {"верно", "ложно"} or final_label not in {"верно", "ложно"}:
            unlabeled += 1
        if lemma_label == "ложно":
            false_intermediate.append(qid)
        if final_label == "ложно":
            false_final.append(qid)
        if _false_level(question, states["LEMMA_RULES_VERSION=2"].get("maintenance_level")):
            false_after.append(qid)
        lines.append(f"## `{qid}` ({source})")
        lines.append("")
        lines.append(f"Вопрос: {question}")
        lines.append("")
        for title, _mode in MODES:
            rendered = ", ".join(f"{key}={states[title][key] or '-'}" for key in SLOTS)
            lines.append(f"- {title}: {rendered}")
        lines.append(f"- Без лемм → леммы: {lemma_label}. {lemma_reason}")
        lines.append(f"- Без лемм → версия 2: {final_label}. {final_reason}")
        lines.append("")
    watch_bad = [qid for qid in WATCH if qid in false_after]
    lines.extend(
        [
            "## Итог",
            "",
            f"- Изменившихся вопросов: {changed}",
            f"- Неразмеченных изменений: {unlabeled}",
            f"- Ложных уровней после версии 2: {len(false_after)}",
            f"- Ложных изменений итогового состояния «без лемм → версия 2»: {len(false_final)}",
            f"- Ложные итоговые изменения: {', '.join(false_final) if false_final else 'нет'}",
            f"- Ложных изменений промежуточного шага: {len(false_intermediate)}",
            f"- Ложные промежуточные изменения: {', '.join(false_intermediate) if false_intermediate else 'нет'}",
            f"- Контрольные вопросы с ложным уровнем: {', '.join(watch_bad) if watch_bad else 'нет'}",
            f"- Применённые подтверждения: {', '.join(applied) if applied else 'нет'}",
            "",
        ]
    )
    if drafts:
        lines.append("## Заготовки подтверждений")
        lines.append("")
        lines.append("```yaml")
        lines.append(yaml.safe_dump(drafts, allow_unicode=True, sort_keys=False).rstrip())
        lines.append("```")
        lines.append("")
    out = PROJECT_ROOT / "reports" / "qa" / f"slots_diff_{date.today().strftime('%Y%m%d')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)
    print(
        f"changed={changed} false_final={len(false_final)} "
        f"false_intermediate={len(false_intermediate)} false_after={len(false_after)} watch_bad={watch_bad}"
    )
    return 0 if not false_after and not false_final and not unlabeled and not watch_bad else 2


if __name__ == "__main__":
    raise SystemExit(main())
