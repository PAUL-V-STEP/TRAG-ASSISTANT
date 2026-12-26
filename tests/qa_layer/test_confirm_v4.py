"""Тесты 234–238 ТЗ 1.4.23: промпт v4 и программы его проверки без платных вызовов."""

from __future__ import annotations

import copy
import hashlib
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import scripts.repeat_question as repeat
from assistant_api.cache import RAGCache
from assistant_api.llm_client import LLMError
from assistant_api.qa_layer.confirm import load_confirm_prompt
from assistant_api.qa_layer.matcher import QADecision
from assistant_api.quality import run_quality
from assistant_api.settings import load_settings
from scripts.evaluate_confirm_ab import (
    PROMPT_SHA,
    V4_CONDITIONS,
    main as evaluate_main,
    parse_args,
    prepare_run,
    require_v4_conditions,
    variant_overrides,
)
from scripts.write_confirm_ab_reports import evaluate_v4, load_runs, v4_run_problems, write_v4_report

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "assistant_api" / "prompts"
REPORTS = ROOT / "reports" / "qa"
DEV2 = ROOT / "assistant_api" / "data" / "qa" / "qa_dev2.yaml"
REJECT = '{"qa_id": "none", "scope": "other", "intent": "parameter_value"}'


# 234


def test_234_v4_is_v3_with_two_rules():
    raw = (PROMPTS / "qa_confirm_ru_v4.txt").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == PROMPT_SHA["v4"]
    assert digest in (ROOT / "docs/TZ-TRAG-1.4.23.md").read_text(encoding="utf-8")
    assert digest in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    lines = raw.splitlines(keepends=True)
    added = [i for i, line in enumerate(lines) if line.decode().startswith(("- Если «Ответ» не сообщает ничего", "- Предыдущее правило не применяется"))]
    assert len(added) == 2 and added[1] == added[0] + 1
    assert b"".join(line for i, line in enumerate(lines) if i not in added) == (PROMPTS / "qa_confirm_ru_v3.txt").read_bytes()
    for name in ("v1", "v2", "v3"):
        assert hashlib.sha256((PROMPTS / f"qa_confirm_ru_{name}.txt").read_bytes()).hexdigest() == PROMPT_SHA[name]


def test_234_env_variable_selects_v4_and_changes_cache_signature(tmp_path, monkeypatch):
    seen = {}
    for number in ("3", "4"):
        monkeypatch.setenv("QA_CONFIRM_MATCHED_PROMPT_VERSION", number)
        settings = load_settings(cli_overrides={"QA_CONFIRM_SHOW_MATCHED": "true"})
        assert settings.sources["QA_CONFIRM_MATCHED_PROMPT_VERSION"] == "env"
        assert load_confirm_prompt(settings) == (PROMPTS / f"qa_confirm_ru_v{number}.txt").read_text(encoding="utf-8")
        cache = RAGCache(tmp_path / f"{number}.db", settings=settings, index_version="v")
        seen[number] = cache._signature("c", "procedure", None, None, "none", None)
    assert seen["3"] != seen["4"]


# 235


def test_235_v4_variant_and_prompt_sha_guard(tmp_path, monkeypatch):
    overrides = variant_overrides("v4")
    assert overrides["QA_CONFIRM_MATCHED_PROMPT_VERSION"] == "4"
    assert overrides["QA_CONFIRM_BAND_SELECTED"] == "false"
    assert (overrides["QA_ITEM_ROWS"], overrides["QA_ITEM_TEXT"]) == ("facts", "with_question")
    args = parse_args(["--variant", "v4", "--run", "1", "--out", str(tmp_path / "r.json"), "--dev-file", str(DEV2)])
    assert len(prepare_run(args)["questions"]) == 100
    with pytest.raises(SystemExit, match="DEV2"):
        prepare_run(parse_args(["--variant", "v4", "--run", "1", "--out", str(tmp_path / "r.json")]))

    def forbidden(**_kwargs):
        raise AssertionError("конвейер не должен создаваться")

    (tmp_path / "qa_confirm_ru_v4.txt").write_text("другой текст", encoding="utf-8")
    monkeypatch.setattr("scripts.evaluate_confirm_ab.PROMPT_DIR", tmp_path)
    monkeypatch.setattr("scripts.evaluate_confirm_ab.RAGPipeline", forbidden)
    monkeypatch.setattr(repeat, "RAGPipeline", forbidden)
    with pytest.raises(SystemExit, match="SHA-256"):
        evaluate_main(["--variant", "v4", "--run", "1", "--out", str(tmp_path / "r.json"), "--dev-file", str(DEV2)])
    with pytest.raises(SystemExit, match="SHA-256"):
        repeat.main(["--id", "n03", "--out", str(tmp_path / "r.json")])


def test_235_other_conditions_stop_before_model():
    settings = load_settings(cli_overrides=variant_overrides("v4"))
    good = SimpleNamespace(
        kb_version=V4_CONDITIONS["kb_version"], qa=SimpleNamespace(qa_base_sha256=V4_CONDITIONS["qa_base_sha256"])
    )
    require_v4_conditions(settings, good)
    good.kb_version = "other"
    with pytest.raises(SystemExit, match="kb_version"):
        require_v4_conditions(settings, good)


def _v4_runs():
    runs = copy.deepcopy(load_runs(REPORTS, "confirm_ab_dev2_v3_1422"))
    for run in runs:
        run.update(variant="v4", prompt_sha256=PROMPT_SHA["v4"], git_sha="abc")
    return runs


def test_235_v4_report_on_saved_runs(tmp_path):
    base = load_runs(REPORTS, "confirm_ab_dev2_v3_1422")
    runs = _v4_runs()
    assert v4_run_problems(runs, base) == []
    same = evaluate_v4(runs, base)
    assert same["accepted"] and same["correct_sum"] == 227 and same["changed"] == [] and not same["target_fixed"]

    for run in runs:
        row = next(item for item in run["results"] if item["id"] == "n003")
        row.update(decision="none", qa_id=None, reason="confirm_reject", confirm_scope="other", decision_correct=True)
    fixed = evaluate_v4(runs, base)
    assert fixed["correct_sum"] == 230 and fixed["target_fixed"] and fixed["changed"] == ["n003"]

    for index in (1, 2, 3):
        (tmp_path / f"confirm_ab_dev2_v3_1422_run{index}.json").write_text(json.dumps(base[index - 1]), encoding="utf-8")
        (tmp_path / f"confirm_ab_dev2_v4_1423_run{index}.json").write_text(json.dumps(runs[index - 1]), encoding="utf-8")
    assert write_v4_report(tmp_path)["accepted"]
    assert "исправлен во всех прогонах" in (tmp_path / "confirm_ab_dev2_v4_1423_svodka.md").read_text(encoding="utf-8")
    assert "Подсказка: v4" in (tmp_path / "dev_band_dev2_v4_1423.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(("keep", "accepted"), [(220, True), (219, False)])
def test_235_v4_threshold(keep, accepted):
    base = load_runs(REPORTS, "confirm_ab_dev2_v3_1422")
    runs = _v4_runs()
    correct = [row for run in runs for row in run["results"] if row["decision_correct"]]
    for row in correct[keep:]:
        row["decision_correct"] = False
    assert evaluate_v4(runs, base)["accepted"] is accepted


def test_235_false_direct_and_invalid_runs_fail():
    base = load_runs(REPORTS, "confirm_ab_dev2_v3_1422")
    runs = _v4_runs()
    runs[1]["results"][0].update(false_direct=True)
    assert evaluate_v4(runs, base)["accepted"] is False
    runs[2]["results"].pop()
    runs[0]["git_sha"] = "def"
    problems = " ".join(v4_run_problems(runs, base))
    assert "не завершены" in problems and "разных коммитах" in problems


# 236


def _row(kind):
    called = kind != "not_called"
    valid = kind in {"reject", "hybrid"}
    reason = {"reject": "confirm_reject", "hybrid": "confirm_scope", "unavailable": "confirm_unavailable"}.get(kind)
    decision = "hybrid" if kind == "hybrid" else "none"
    return {"decision": decision, "qa_id": None, "reason": reason, "confirm_called": called, "valid": valid, "ok": kind == "reject"}


@pytest.mark.parametrize(
    ("kinds", "status", "total"),
    [
        (["reject"] * 50, "passed", 45),
        (["reject", "hybrid"] + ["reject"] * 48, "failed", 45),
        (["unavailable"] * 5 + ["reject"] * 45, "passed", 50),
        (["reject"] * 10 + ["unavailable"] * 6 + ["reject"] * 34, "incomplete", 16),
        (["reject", "not_called"], "not_called", 2),
    ],
)
def test_236_counting(kinds, status, total):
    rows = []
    assert repeat.run_series(lambda number: _row(kinds[number - 1]), rows, 45, 50) == status
    assert len(rows) == total


# 237 и 238


class FakeQA:
    qa_base_sha256 = V4_CONDITIONS["qa_base_sha256"]

    def __init__(self, replies):
        self.replies = replies
        self.calls = 0

    def items_problem(self):
        return None

    def lookup(self, nq, request_uuid=None, origin=None, llm_client=None):
        kind = self.replies[self.calls % len(self.replies)]
        self.calls += 1
        if kind == "not_called":
            return QADecision(decision="none", reason="above_hybrid", d1=0.5)
        llm_client.chat([{"role": "user", "content": nq.raw}], kind="qa_confirm", request_uuid=request_uuid, origin=origin)
        if kind == "hybrid":
            return QADecision(decision="hybrid", qa_id="qa026", reason="confirm_scope", d1=0.364)
        return QADecision(decision="none", reason="confirm_reject", d1=0.364)


class FakeClient:
    def __init__(self, fail_at=()):
        self.fail_at = set(fail_at)
        self.calls = 0

    def chat(self, _messages, **kwargs):
        assert kwargs["kind"] == "qa_confirm"
        self.calls += 1
        if self.calls in self.fail_at:
            raise LLMError("timeout", kind="qa_confirm", model="m", attempts=[], error_type="APITimeoutError")
        return SimpleNamespace(content=REJECT)


@pytest.fixture
def series(tmp_path, monkeypatch):
    monkeypatch.setenv("TRAG_DATA_DIR", str(tmp_path / "data"))
    seen = SimpleNamespace(settings=None, memories=[], pipeline=None)

    def start(replies=("reject",), fail_at=(), extra=()):
        def build(settings):
            seen.settings = settings
            seen.pipeline = SimpleNamespace(
                qa=FakeQA(list(replies)),
                llm_client=FakeClient(fail_at),
                kb_version=V4_CONDITIONS["kb_version"],
                request_log=None,
            )
            return seen.pipeline

        original = repeat.normalize_query

        def normalize(question, memory, **kwargs):
            seen.memories.append(memory)
            return original(question, memory, **kwargs)

        monkeypatch.setattr(repeat, "RAGPipeline", build)
        monkeypatch.setattr(repeat, "normalize_query", normalize)
        return repeat.main(["--id", "n03", "--out", str(tmp_path / "n03.json"), *extra])

    seen.start = start
    seen.out = tmp_path / "n03.json"
    return seen


def test_237_238_full_series(series):
    assert series.start() == 0
    assert len({id(memory) for memory in series.memories}) == 45
    assert series.settings.EXACT_CACHE_ENABLED is False and series.settings.SEMANTIC_CACHE_ENABLED is False
    assert series.settings.QA_CONFIRM_BAND_SELECTED is True
    data = json.loads(series.out.read_text(encoding="utf-8"))
    assert (data["status"], data["valid"], data["errors"]) == ("passed", 45, 0)
    for key in ("git_sha", "qa_base_sha256", "prompt_sha256", "model", "kb_version", "cost"):
        assert data[key]
    assert data["question"] == "Какой момент затяжки резьбовых соединений рамы?"
    assert set(data["results"][0]) >= {"decision", "qa_id", "reason", "reply", "d1", "request_uuid"}
    assert data["results"][0]["reply"] == REJECT
    assert len({row["request_uuid"] for row in data["results"]}) == 45


def test_237_one_hybrid_fails_but_series_is_completed(series):
    assert series.start(replies=["reject"] * 9 + ["hybrid"] + ["reject"] * 40) == 2
    data = json.loads(series.out.read_text(encoding="utf-8"))
    assert (data["valid"], data["errors"]) == (45, 1)


def test_237_timeout_is_not_counted(series):
    assert series.start(fail_at=(3,)) == 0
    data = json.loads(series.out.read_text(encoding="utf-8"))
    assert (data["total"], data["valid"], data["confirm_unavailable"]) == (46, 45, 1)


def test_237_not_called_stops_and_keeps_data(series):
    with pytest.raises(SystemExit, match="не тот путь"):
        series.start(replies=["not_called"])
    assert json.loads(series.out.read_text(encoding="utf-8"))["status"] == "not_called"


def test_237_existing_file_and_unknown_id_stop_before_model(tmp_path, monkeypatch):
    def forbidden(**_kwargs):
        raise AssertionError("конвейер не должен создаваться")

    monkeypatch.setattr(repeat, "RAGPipeline", forbidden)
    with pytest.raises(SystemExit, match="нет вопроса"):
        repeat.main(["--id", "n999", "--out", str(tmp_path / "new.json")])
    out = tmp_path / "old.json"
    out.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit, match="уже есть"):
        repeat.main(["--id", "n03", "--out", str(out)])
    assert out.read_text(encoding="utf-8") == "{}"


def test_238_cost_is_read_from_journal(tmp_path):
    path = tmp_path / "r.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE llm_calls (request_uuid TEXT, cost_rub REAL, cost_source TEXT)")
    conn.executemany("INSERT INTO llm_calls VALUES (?,?,?)", [("a", 0.03, "actual"), ("a", None, "unknown"), ("b", 5, "actual")])
    conn.commit()
    conn.close()
    assert repeat.series_cost(SimpleNamespace(db_path=path), ["a"]) == {"calls": 2, "cost_rub": 0.03, "unknown": 1}


def test_238_quality_report_shows_prompt_and_watched_tests(tmp_path):
    settings = load_settings(
        cli_overrides={"TRAG_DATA_DIR": str(tmp_path), "QA_CONFIRM_SHOW_MATCHED": "true", "QA_CONFIRM_MATCHED_PROMPT_VERSION": "4"}
    )
    rows = [
        {"id": "n03", "type": "no_match", "status": "pass", "pass": True, "decision": "none", "got_id": None,
         "reason": "confirm_reject", "quality_run_id": "r"}
    ]
    run_quality(
        settings,
        run_tests_fn=lambda: rows,
        pipeline_parts_fn=lambda _settings: (SimpleNamespace(index_version="idx"), "kb", None),
    )
    report = (tmp_path / "reports" / "quality_gpt-6-luna.md").read_text(encoding="utf-8")
    assert f"Промпт qa_confirm: v4, SHA-256 `{PROMPT_SHA['v4']}`" in report
    assert "- `n03`: none/-/confirm_reject/pass; none/-/confirm_reject/pass; none/-/confirm_reject/pass" in report
    assert "- `t042`: нет данных" in report
    saved = json.loads((tmp_path / "reports" / "quality_gpt-6-luna.json").read_text(encoding="utf-8"))
    assert saved["qa_confirm_prompt"] == {"version": "4", "sha256": PROMPT_SHA["v4"]}
