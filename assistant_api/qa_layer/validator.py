from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import yaml
from rapidfuzz import fuzz

from assistant_api.normalization.period import normalize_period
from assistant_api.normalization.schema import CONDITIONS, INTENTS, LEVELS, NODES
from assistant_api.normalization.canonicalizer import canonicalize
from assistant_api.qa_layer.document import DocumentParts
from assistant_api.qa_layer.loader import fact_norm, load_qa_base, load_qa_tests
from assistant_api.qa_layer.review import canonical_json, review_hash, verified_state
from assistant_api.qa_layer.responder import numbers_with_units

ID_RE = re.compile(r"^qa\d{3}$")
FORBIDDEN = ["ТО-2", "МПа", "Н·м"]
NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_FIELDS = (
    "id", "question", "paraphrases", "answer", "source", "intent", "facts",
    "status", "verified_by", "verified_at",
)
KNOWN_FIELDS = {
    *REQUIRED_FIELDS,
    "node", "maintenance_level", "condition", "period", "answer_group", "tags",
    "source_note", "derived", "external_doc_ids", "invalid_reason", "review_note",
    "verified_hash", "verified_sections",
}
INVALID_REASONS = {"no_source", "not_in_document", "external_document", "contradicts_document"}


@dataclass
class Issue:
    severity: str
    code: str
    qa_id: str
    text: str
    related: tuple[str, ...] = field(default_factory=tuple)
    similarity_key: str | None = None
    pair_sha256: str | None = None
    forms: tuple[str, str] | None = None
    score: float | None = None

    def format(self, severity: str | None = None) -> str:
        return f"{severity or self.severity} {self.code} {self.qa_id}: {self.text}"


def _pair_data(rule: str, id1: str, id2: str, form1: str, form2: str) -> tuple[str, str, str, str]:
    first_id, second_id = sorted((id1, id2))
    if id1 == first_id:
        first_form, second_form = form1, form2
    else:
        first_form, second_form = form2, form1
    key = f"{rule}:{first_id}:{second_id}"
    pair_hash = hashlib.sha256(canonical_json([fact_norm(first_form), fact_norm(second_form)])).hexdigest()
    return key, pair_hash, first_id, second_id


def _read_reviewers(settings) -> set[str]:
    path = settings.resolve_path("QA_REVIEWERS_FILE")
    if not path or not path.exists():
        return set()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    rows = data if isinstance(data, list) else data.get("reviewers") or []
    return {str(row.get("name")) for row in rows if isinstance(row, dict) and row.get("name")}


def _similarity_decisions(settings, reviewers: set[str]) -> tuple[dict[tuple[str, str], str], list[str]]:
    """Последнее решение отдельно для каждой (similarity_key, pair_sha256)."""
    path = settings.resolve_path("QA_REVIEW_LOG")
    if not path or not path.exists():
        return {}, []
    latest: dict[tuple[str, str], str] = {}
    unknown_warnings = []
    with path.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = yaml.safe_load(line)
            except yaml.YAMLError:
                continue
            if not isinstance(row, dict) or row.get("action") != "similarity_reviewed":
                continue
            key = row.get("similarity_key")
            if not key:
                continue
            if row.get("by") not in reviewers:
                unknown_warnings.append(f"строка {line_no}: проверяющий {row.get('by')} вне reviewers.yaml")
                continue
            if row.get("phase") != "done":
                continue
            pair_hash = str(row.get("pair_sha256") or "")
            latest[(key, pair_hash)] = str(row.get("decision") or "")
    return latest, unknown_warnings


class QAValidator:
    def __init__(self, settings, kb_text: str, kb_name: str):
        self.settings = settings
        self.kb_text = kb_text
        self.kb_name = kb_name
        self.document = DocumentParts.parse(kb_text)
        self.issues: list[Issue] = []
        self.data: dict = {}
        self.states: dict[str, str] = {}
        self.reviewers = _read_reviewers(settings)
        self.similarity_decisions, self.reviewer_warnings = _similarity_decisions(settings, self.reviewers)
        self.base_path = settings.resolve_path("QA_BASE_FILE")

    def add(self, severity: str, code: str, qa_id: str, text: str, *, related=(), similarity=None, forms=None, score=None):
        key, pair_hash = similarity or (None, None)
        self.issues.append(
            Issue(
                severity=severity,
                code=code,
                qa_id=str(qa_id),
                text=text,
                related=tuple(related),
                similarity_key=key,
                pair_sha256=pair_hash,
                forms=forms,
                score=score,
            )
        )

    def run(self, data: dict | None = None) -> None:
        if data is not None:
            self.data = data
        else:
            try:
                raw = self.base_path.read_bytes()
                text = raw.decode("utf-8")
            except (OSError, UnicodeError) as exc:
                self.add("ERR", "V-01", "file", f"файл не читается как UTF-8: {exc}")
                return
            if re.search(r"(?m)^[ \t]*\t", text):
                self.add("ERR", "V-01", "file", "табуляция в отступах")
            try:
                self.data = load_qa_base(self.base_path)
            except (OSError, ValueError, yaml.YAMLError) as exc:
                self.add("ERR", "V-01", "file", f"YAML не разобран: {exc}")
                return
        if not isinstance(self.data, dict) or self.data.get("schema_version") != 2 or "records" not in self.data:
            self.add("ERR", "V-01", "file", "нужны mapping, schema_version: 2 и records")
            return
        records = self.data.get("records")
        if not isinstance(records, list):
            self.add("ERR", "V-01", "file", "records не список")
            return

        tests = self._load_tests()
        self._check_records(records, tests)
        self._check_pairs(records)
        self._check_tests(records, tests)
        self._check_review_state(records)
        for warning in self.reviewer_warnings:
            self.add("WARN", "REVIEWER", "journal", warning)

    def _load_tests(self) -> list[dict]:
        path = self.settings.resolve_path("QA_TESTS_FILE")
        if not path or not path.exists():
            return []
        data = load_qa_tests(path)
        if data.get("schema_version") not in (None, 2):
            self.add("ERR", "V-17", "tests", "schema_version не 2")
        return data.get("tests") or []

    def _check_records(self, records: list[dict], tests: list[dict]) -> None:
        seen_ids = set()
        for record in records:
            rid = record.get("id")
            if not rid or not ID_RE.match(str(rid)):
                self.add("ERR", "V-02", rid, "id не qaNNN")
            if rid in seen_ids:
                self.add("ERR", "V-02", rid, "дубликат id")
            seen_ids.add(rid)
            for name in REQUIRED_FIELDS:
                if name not in record:
                    self.add("ERR", "V-02", rid, f"нет поля {name}")
            for name in record:
                if name not in KNOWN_FIELDS:
                    self.add("WARN", "V-02", rid, f"неизвестное поле {name}")
            status = record.get("status")
            if status not in {"active", "disabled", "invalid"}:
                self.add("ERR", "V-02", rid, f"status {status}")
            if status == "active" and not record.get("facts"):
                self.add("ERR", "V-02", rid, "у активной записи пустые facts")
            if status == "active" and not record.get("source"):
                self.add("ERR", "V-02", rid, "у активной записи пустой source")
            if status == "disabled" and not record.get("review_note"):
                self.add("ERR", "V-02", rid, "у disabled нет review_note")
            if status == "invalid":
                if record.get("invalid_reason") not in INVALID_REASONS:
                    self.add("ERR", "V-25", rid, "у invalid нет корректной invalid_reason")
                if not record.get("review_note"):
                    self.add("ERR", "V-25", rid, "у invalid нет review_note")
                if record.get("answer_group"):
                    self.add("ERR", "V-25", rid, "у invalid не должно быть answer_group")
            self._check_slots(record)
            self._check_sources(record)
            self._check_facts_numbers(record)
            self._check_support(record)
            self._check_glossary_rules(record)
            self._check_verified_shape(record)
            self._check_external_docs(record)

    def _check_slots(self, record: dict) -> None:
        rid = record["id"]
        if record.get("intent") not in INTENTS:
            self.add("ERR", "V-03", rid, f"intent {record.get('intent')}")
        if record.get("node") not in NODES and record.get("node") is not None:
            self.add("ERR", "V-03", rid, f"node {record.get('node')}")
        if record.get("maintenance_level") not in LEVELS and record.get("maintenance_level") is not None:
            self.add("ERR", "V-03", rid, f"maintenance_level {record.get('maintenance_level')}")
        if record.get("condition") not in CONDITIONS and record.get("condition") is not None:
            self.add("ERR", "V-03", rid, f"condition {record.get('condition')}")
        period = record.get("period")
        for value in period if isinstance(period, list) else ([period] if period else []):
            if normalize_period(value) != value:
                self.add("ERR", "V-04", rid, f"period «{value}» не канонический")

    def _check_sources(self, record: dict) -> None:
        rid = record["id"]
        if record.get("status") == "invalid":
            return
        for source in record.get("source") or []:
            if re.fullmatch(r"\d+", str(source)) or not self.document.exists(source):
                hint = ""
                facts = record.get("facts") or []
                if facts:
                    found = None
                    if re.fullmatch(r"\d+", str(source)):
                        general = f"Раздел {source}. Общие положения"
                        if fact_norm(facts[0]) in fact_norm(self.document.parts.get(general, "")):
                            found = general
                    found = found or self.document.find_fact(facts[0])
                    if found:
                        hint = f"; факты найдены в «{found}»"
                self.add("ERR", "V-05", rid, f"source «{source}» не допускается или не существует{hint}")

    def _source_text(self, record: dict) -> str:
        return "\n".join(self.document.text_for(source) for source in record.get("source") or [])

    def _check_facts_numbers(self, record: dict) -> None:
        rid = record["id"]
        if record.get("status") == "invalid":
            return
        answer = record.get("answer") or ""
        source_text = self._source_text(record)
        for fact in record.get("facts") or []:
            if fact_norm(fact) not in fact_norm(source_text):
                found = self.document.find_fact(fact)
                hint = f"; найден в «{found}»" if found else ""
                self.add("ERR", "V-06", rid, f"факт «{fact}» не найден в частях source{hint}")
            if fact_norm(fact) not in fact_norm(answer):
                self.add("ERR", "V-07", rid, f"факт «{fact}» не найден в ответе")
        for word in FORBIDDEN:
            if word in answer:
                self.add("ERR", "V-11", rid, f"в ответе «{word}»")

        derived_values = self._check_derived(record, source_text)
        answer_without_refs = re.sub(r"\s*\((?:пп?|разд)\.[^)]*\)", "", answer)
        for number in NUM_RE.findall(answer_without_refs):
            if number in derived_values:
                continue
            if not self._number_in_text(number, source_text):
                self.add("ERR", "V-08", rid, f"число {number} не найдено в частях source")
        for item in numbers_with_units(answer):
            if not any(fact_norm(item) in fact_norm(fact) for fact in record.get("facts") or []):
                self.add("WARN", "V-09", rid, f"число с единицей «{item}» не входит в facts")
        self._check_answer_refs(record)

    def _number_in_text(self, number: str, text: str) -> bool:
        return number in text or number.replace(",", ".") in text.replace(",", ".")

    def _check_derived(self, record: dict, source_text: str) -> set[str]:
        rid = record["id"]
        derived = record.get("derived")
        if derived is None:
            return set()
        if not isinstance(derived, list):
            self.add("ERR", "V-08", rid, "derived не список")
            return set()
        exempt = set()
        answer = record.get("answer") or ""
        for item in derived:
            if not isinstance(item, dict) or not {"value", "terms", "unit", "round_to"} <= set(item):
                self.add("ERR", "V-08", rid, "derived требует value, terms, unit, round_to")
                continue
            value_text = str(item["value"])
            value_match = NUM_RE.search(value_text)
            unit = item["unit"]
            if unit not in {"ч", "мин"} or not value_match:
                self.add("ERR", "V-08", rid, f"некорректный derived {value_text}")
                continue
            value = Decimal(value_match.group(0).replace(",", "."))
            terms = []
            valid = True
            for term in item["terms"]:
                match = NUM_RE.search(str(term))
                if not match:
                    valid = False
                    continue
                number_text = match.group(0)
                if number_text not in answer or not self._number_in_text(number_text, source_text):
                    self.add("ERR", "V-08", rid, f"слагаемое «{term}» не найдено в answer/source")
                    valid = False
                number = Decimal(number_text.replace(",", "."))
                term_unit = "мин" if re.search(r"мин", str(term), re.I) else "ч"
                if unit == "ч" and term_unit == "мин":
                    number /= Decimal(60)
                terms.append(number)
            rounded = (sum(terms, Decimal(0)) / Decimal(str(item["round_to"]))).quantize(
                Decimal(1), rounding=ROUND_HALF_UP
            ) * Decimal(str(item["round_to"]))
            if rounded != value:
                self.add("ERR", "V-08", rid, f"derived {value_text}: сумма/округление даёт {rounded}")
                valid = False
            if valid:
                exempt.add(value_match.group(0))
        return exempt

    def _check_answer_refs(self, record: dict) -> None:
        answer = record.get("answer") or ""
        mentioned = set()
        for match in re.finditer(r"\((?:пп?|разд)\.\s*([^)]+)\)", answer):
            content = match.group(1)
            numbers = re.findall(r"\d+(?:\.\d+)*", content)
            if match.group(0).startswith("(разд") and "общие положения" in content and numbers:
                mentioned.add(f"Раздел {numbers[0]}. Общие положения")
            else:
                mentioned.update(numbers)
        for match in re.finditer(r"глоссарий:\s*([^)]+)", answer, re.I):
            mentioned.add("Глоссарий: " + match.group(1).strip())
        if mentioned and mentioned != set(record.get("source") or []):
            self.add("WARN", "V-10", record["id"], f"ссылки в ответе {sorted(mentioned)} не совпадают с source {record.get('source')}")

    def _check_support(self, record: dict) -> None:
        if record.get("status") != "active":
            return
        rid = record["id"]
        sources = record.get("source") or []
        existing = [source for source in sources if self.document.exists(source)]
        if not sources or not existing:
            self.add("ERR", "V-24", rid, "ошибочная запись: нет существующей опоры; установите status=invalid")
            return
        facts_found = any(self.document.find_fact(fact) for fact in record.get("facts") or [])
        answer_without_refs = re.sub(r"\s*\((?:пп?|разд)\.[^)]*\)", "", record.get("answer") or "")
        numbers_found = any(self.document.find_fact(number) for number in NUM_RE.findall(answer_without_refs))
        if not facts_found and not numbers_found:
            self.add("ERR", "V-24", rid, "ошибочная запись: факты и числа не найдены в документе; установите status=invalid")

    def _check_glossary_rules(self, record: dict) -> None:
        if record.get("status") == "invalid":
            return
        rid = record["id"]
        sources = record.get("source") or []
        glossary = [source for source in sources if source.startswith("Глоссарий: ")]
        if glossary and len(glossary) == len(sources) and record.get("intent") in {"parameter_value", "procedure", "periodicity", "safety"}:
            self.add("WARN", "V-26", rid, "параметр/процедура/периодичность/безопасность опираются только на глоссарий")
        facts = record.get("facts") or []
        for source in glossary:
            locations = []
            for fact in facts:
                found = None
                for key, text in self.document.parts.items():
                    if not key.startswith("Глоссарий: ") and fact_norm(fact) in fact_norm(text):
                        found = key
                        break
                if found:
                    locations.append(found)
            if facts and len(locations) == len(facts):
                self.add("WARN", "V-27", rid, f"факты {source} также есть в тексте: {sorted(set(locations))}")

    def _check_verified_shape(self, record: dict) -> None:
        rid = record["id"]
        reviewer = record.get("verified_by")
        at = record.get("verified_at")
        hash_value = record.get("verified_hash")
        sections = record.get("verified_sections")
        if reviewer == "draft-ai":
            if at is not None or hash_value is not None or sections is not None:
                self.add("ERR", "V-21", rid, "у draft-ai служебные поля должны быть пусты")
            return
        if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 100:
            self.add("ERR", "V-21", rid, "verified_by не имя проверяющего")
        if not self._valid_date(at):
            self.add("ERR", "V-21", rid, "verified_at не дата YYYY-MM-DD или дата в будущем")
        if (hash_value is None) != (sections is None):
            self.add("ERR", "V-21", rid, "заполнен только один отпечаток")
        if hash_value is not None and not HASH_RE.match(str(hash_value)):
            self.add("ERR", "V-21", rid, "verified_hash не 64 hex")
        if sections is not None:
            if not isinstance(sections, dict):
                self.add("ERR", "V-21", rid, "verified_sections не mapping")
            else:
                expected_sources = set(record.get("source") or [])
                if record.get("status") == "invalid":
                    expected_sources = {s for s in expected_sources if self.document.exists(s)}
                if set(sections) != expected_sources:
                    self.add("ERR", "V-21", rid, "ключи verified_sections не совпадают с source")

    def _valid_date(self, value) -> bool:
        if isinstance(value, datetime):
            parsed = value.date()
        elif isinstance(value, date):
            parsed = value
        elif isinstance(value, str):
            try:
                parsed = date.fromisoformat(value)
            except ValueError:
                return False
        else:
            return False
        return parsed <= date.today()

    def _check_external_docs(self, record: dict) -> None:
        values = record.get("external_doc_ids")
        if not values:
            return
        catalog_path = self.settings.resolve_path("MISSING_DOCS_FILE")
        known = set()
        if catalog_path and catalog_path.exists():
            data = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}
            known = {row.get("doc_id") for row in data.get("documents") or [] if isinstance(row, dict)}
        for doc_id in values:
            if doc_id not in known:
                self.add("WARN", "V-02", record["id"], f"неизвестный doc_id {doc_id}")

    def _check_pairs(self, records: list[dict]) -> None:
        active = [r for r in records if r.get("status") == "active"]
        forms = []
        duplicates = {}
        for record in records:
            rid = record["id"]
            for text in [record.get("question") or "", *(record.get("paraphrases") or [])]:
                normalized = fact_norm(text)
                previous = duplicates.get(normalized)
                if previous and previous != rid:
                    self.add("ERR", "V-12", rid, f"точный дубль с {previous}", related=(previous,))
                duplicates[normalized] = rid
                if record.get("status") == "active":
                    forms.append((rid, text))
        items = forms
        for i, (id1, form1) in enumerate(items):
            for id2, form2 in items[i + 1 :]:
                if id1 == id2:
                    continue
                score = fuzz.token_set_ratio(fact_norm(form1), fact_norm(form2))
                if score > self.settings.QA_PARAPHRASE_DUP_THRESHOLD:
                    key, pair_hash, first, second = _pair_data("V-13", id1, id2, form1, form2)
                    self.add(
                        "WARN", "V-13", first, f"близкий дубль с {second}, score={score:.2f}",
                        related=(second,), similarity=(key, pair_hash), forms=(form1, form2), score=score,
                    )

        groups = defaultdict(list)
        for record in records:
            if record.get("status") != "invalid":
                groups[(record.get("intent"), record.get("maintenance_level"))].append(record)
        for items_group in groups.values():
            general = [r for r in items_group if r.get("condition") is None]
            conditional = [r for r in items_group if r.get("condition")]
            for g in general:
                own = set(g.get("facts") or [])
                other_general = [r for r in general if r["id"] != g["id"]]
                other_facts = set().union(*(set(r.get("facts") or []) for r in other_general)) if other_general else set()
                for c in conditional:
                    for fact in own & set(c.get("facts") or []):
                        if fact not in other_facts and len(general) == 1:
                            self.add("ERR", "V-16", g["id"], f"правило 13.6 факт «{fact}»", related=(c["id"],))

        canonical_groups = defaultdict(list)
        for record in active:
            can = canonicalize(record["question"], settings=self.settings)["canonical"]
            canonical_groups[can].append(record)
        for can, items_group in canonical_groups.items():
            answers = {r.get("answer") for r in items_group}
            if len(items_group) > 1 and len(answers) > 1:
                ids = [r["id"] for r in items_group]
                self.add("ERR", "V-15", ids[0], f"каноническая коллизия с {ids[1:]}", related=tuple(ids[1:]))

        for i, a in enumerate(records):
            if a.get("status") == "invalid":
                continue
            for b in records[i + 1 :]:
                if b.get("status") == "invalid":
                    continue
                if (a.get("answer_group") or a["id"]) == (b.get("answer_group") or b["id"]):
                    continue
                if (
                    a.get("intent") == b.get("intent")
                    and a.get("maintenance_level") == b.get("maintenance_level")
                    and a.get("condition") == b.get("condition")
                    and a.get("facts")
                    and set(a.get("facts") or []) == set(b.get("facts") or [])
                    and fuzz.token_set_ratio(a.get("answer", ""), b.get("answer", "")) >= 85
                ):
                    self.add("ERR", "V-14", a["id"], f"скрытый дубль с {b['id']}", related=(b["id"],))

    def _check_tests(self, records: list[dict], tests: list[dict]) -> None:
        by_id = {r["id"]: r for r in records}
        active = {r["id"]: r for r in records if r.get("status") == "active"}
        match_ids = set()
        for test in tests:
            tid = test.get("id")
            related = set()
            for field_name in ("expected_id", "accept_ids", "must_not", "near"):
                value = test.get(field_name)
                for rid in value if isinstance(value, list) else ([value] if value else []):
                    if rid != "none":
                        related.add(rid)
                    if rid not in by_id and rid != "none":
                        self.add("ERR", "V-17", tid, f"{field_name} неизвестный {rid}", related=tuple(related))
            expected = test.get("expected_id")
            group = by_id.get(expected, {}).get("answer_group")
            for rid in test.get("accept_ids") or []:
                if by_id.get(rid, {}).get("answer_group") != group:
                    self.add("ERR", "V-17", tid, f"accept_ids {rid} не из группы {expected}", related=(expected, rid))
            if test.get("type") == "match":
                if expected and expected != "none":
                    match_ids.add(expected)
                match_ids.update(test.get("accept_ids") or [])
            for field_name in ("expected_id", "accept_ids"):
                value = test.get(field_name)
                for rid in value if isinstance(value, list) else ([value] if value else []):
                    if by_id.get(rid, {}).get("status") == "invalid":
                        self.add("ERR", "V-25", rid, f"на invalid ссылается тест {tid}", related=(tid,))
            self._check_test_leak(test, active)
        for test in self._holdout_tests():
            self._check_test_leak(test, active)
        for rid in active:
            if rid not in match_ids:
                self.add("WARN", "V-19", rid, "у активной записи нет match-теста")

    def _holdout_tests(self) -> list[dict]:
        path = self.settings.resolve_path("QA_HOLDOUT_FILE")
        if not path or not path.exists():
            return []
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        rows = data.get("tests") or data.get("questions") or data.get("holdout") or []
        return rows if isinstance(rows, list) else []

    def _check_test_leak(self, test: dict, active: dict[str, dict]) -> None:
        question = test.get("question") or ""
        for rid, record in active.items():
            for form in [record.get("question") or "", *(record.get("paraphrases") or [])]:
                if fact_norm(question) == fact_norm(form):
                    self.add("ERR", "V-18", test.get("id"), f"точная утечка в {rid}", related=(rid,))
                    continue
                score = fuzz.token_set_ratio(fact_norm(question), fact_norm(form))
                if score >= self.settings.QA_TEST_LEAK_THRESHOLD:
                    key, pair_hash, first, second = _pair_data("V-18", test.get("id"), rid, question, form)
                    self.add(
                        "WARN", "V-18", first, f"сходство с {second}, score={score:.2f}",
                        related=(second,), similarity=(key, pair_hash), forms=(question, form), score=score,
                    )

    def _check_review_state(self, records: list[dict]) -> None:
        for record in records:
            rid = record["id"]
            state = verified_state(record, self.document)
            self.states[rid] = state
            if record.get("verified_by") in (None, "draft-ai"):
                continue
            expected_hash = record.get("verified_hash")
            if not expected_hash:
                self.add("WARN", "V-22", rid, "нет verified_hash; запись непроверенная")
            elif expected_hash != review_hash(record):
                self.add("WARN", "V-22", rid, "verified_hash устарел")
            sections = record.get("verified_sections")
            if sections is not None:
                from assistant_api.qa_layer.review import verified_sections_current
                actual = verified_sections_current(record, self.document)
                if sections != actual:
                    changed = sorted(set(sections) | set(actual))
                    self.add("WARN", "V-23", rid, f"verified_sections устарели: {changed}")
        unverified = sum(1 for r in records if r.get("status") == "active" and self.states.get(r["id"]) != "verified")
        if unverified:
            self.add("WARN", "W-01", "records", f"непроверенных активных записей: {unverified}")

    def result(self, *, strict=False, ids: set[str] | None = None) -> tuple[list[str], list[str], dict]:
        errors, warns = [], []
        known_ids = set(self.states)
        unknown = (ids or set()) - known_ids
        for rid in sorted(unknown):
            errors.append(f"ERR ARGS {rid}: неизвестный id")
        for issue in self.issues:
            if ids and issue.code != "V-01" and issue.qa_id not in ids and not (set(issue.related) & ids):
                continue
            severity = issue.severity
            if strict and severity == "WARN" and issue.code != "W-01" and not (ids and issue.code == "V-20"):
                if issue.code in {"V-13", "V-18"}:
                    reviewed = self.similarity_decisions.get((issue.similarity_key, issue.pair_sha256)) == "false_positive"
                    if not reviewed:
                        severity = "ERR"
                else:
                    severity = "ERR"
            target = errors if severity == "ERR" else warns
            target.append(issue.format(severity))
        report = {
            "records": len(self.states),
            "verified_states": self.states,
            "kb_version": hashlib.sha256(self.kb_text.encode("utf-8")).hexdigest()[:12],
            "qa_base_sha256": hashlib.sha256(self.base_path.read_bytes()).hexdigest() if self.base_path.exists() else None,
        }
        return errors, warns, report


def validate_qa(settings, kb_text: str, kb_name: str, *, strict=False, ids: set[str] | None = None) -> tuple[list[str], list[str], dict]:
    validator = QAValidator(settings, kb_text, kb_name)
    validator.run()
    return validator.result(strict=strict or getattr(settings, "QA_VALIDATE_STRICT", False), ids=ids)
