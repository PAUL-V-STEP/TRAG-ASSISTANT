"""Проверка промпта v3 и скриптов сравнения без платных вызовов."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant_api.normalization.schema import Entities, InputFix, NormalizedQuery
from assistant_api.qa_layer.band import accept_matched, write_confirm_ab
from assistant_api.qa_layer.confirm import confirm_messages, effective_prompt_version, load_confirm_prompt
from assistant_api.settings import SPECS
from scripts.evaluate_confirm_ab import load_question_set, prepare_run, prompt_path, require_prompt
from scripts.write_confirm_ab_reports import main as write_reports

ROOT = Path(__file__).resolve().parents[2]


def nq(text="Какова трудоемкость ТО-1?"):
    return NormalizedQuery(
        raw=text,
        cleaned=text,
        input_fix=InputFix(text=text),
        standalone=text,
        canonical="",
        intent="parameter_value",
        entities=Entities(),
    )


def test_prompt_files_load_by_variant():
    v1 = SimpleNamespace(QA_CONFIRM_SHOW_MATCHED=False, QA_CONFIRM_MATCHED_PROMPT_VERSION=2)
    v2 = SimpleNamespace(QA_CONFIRM_SHOW_MATCHED=True, QA_CONFIRM_MATCHED_PROMPT_VERSION=2)
    v3 = SimpleNamespace(QA_CONFIRM_SHOW_MATCHED=True, QA_CONFIRM_MATCHED_PROMPT_VERSION=3)
    assert effective_prompt_version(v1) == "1"
    assert effective_prompt_version(v2) == "2"
    assert effective_prompt_version(v3) == "3"
    assert load_confirm_prompt(v1) == (ROOT / "assistant_api/prompts/qa_confirm_ru_v1.txt").read_text(encoding="utf-8")
    assert load_confirm_prompt(v2) == (ROOT / "assistant_api/prompts/qa_confirm_ru_v2.txt").read_text(encoding="utf-8")
    assert load_confirm_prompt(v3) == (ROOT / "assistant_api/prompts/qa_confirm_ru_v3.txt").read_text(encoding="utf-8")
    assert prompt_path("v1").name == "qa_confirm_ru_v1.txt"
    assert prompt_path("v2").name == "qa_confirm_ru_v2.txt"
    assert prompt_path("v3").name == "qa_confirm_ru_v3.txt"


def test_working_prompt_is_v3_and_rollback_is_v1():
    specs = {spec.name: spec.default for spec in SPECS}
    assert specs["QA_CONFIRM_SHOW_MATCHED"] is True
    assert specs["QA_CONFIRM_MATCHED_PROMPT_VERSION"] == 3
    assert effective_prompt_version(SimpleNamespace(**specs)) == "3"
    assert effective_prompt_version(SimpleNamespace(**{**specs, "QA_CONFIRM_SHOW_MATCHED": False})) == "1"
    for name in ("env.example", "env/production.env"):
        lines = (ROOT / name).read_text(encoding="utf-8").splitlines()
        assert "QA_CONFIRM_SHOW_MATCHED=true" in lines
        assert "QA_CONFIRM_MATCHED_PROMPT_VERSION=3" in lines


def test_v1_confirm_message_unchanged():
    settings = SimpleNamespace(
        QA_CONFIRM_SHOW_MATCHED=False,
        QA_CONFIRM_MATCHED_PROMPT_VERSION=2,
        QA_CONFIRM_MATCHED_MAX_CHARS=300,
    )
    query = nq("Какова трудоемкость ТО-1?")
    candidates = [{"qa_id": "qa001", "matched_kind": "paraphrase", "matched_text": "Сколько длится ТО-1?"}]
    records = {"qa001": {"question": "Какова трудоемкость ТО-1?", "answer": "2 ч."}}
    messages = confirm_messages(query, candidates, records, 1500, settings)
    assert messages[0]["content"] == (ROOT / "assistant_api/prompts/qa_confirm_ru_v1.txt").read_text(encoding="utf-8")
    assert messages[1]["content"] == (
        "Исходный вопрос: Какова трудоемкость ТО-1?\n"
        "Standalone: Какова трудоемкость ТО-1?\n"
        "Кандидаты:\n"
        "- qa001: Какова трудоемкость ТО-1?\n"
        "  Ответ: 2 ч."
    )
    assert "Найдено по" not in messages[1]["content"]


def test_unknown_variant_stops_before_model():
    with pytest.raises(SystemExit, match="неизвестный вариант"):
        require_prompt("v9")


def test_missing_prompt_stops_before_model(monkeypatch, tmp_path):
    monkeypatch.setattr("scripts.evaluate_confirm_ab.PROMPT_DIR", tmp_path)
    with pytest.raises(SystemExit, match="нет файла промпта"):
        require_prompt("v3")


def test_wrong_prompt_sha_stops_before_model(monkeypatch, tmp_path):
    prompt = tmp_path / "qa_confirm_ru_v3.txt"
    prompt.write_text("другой текст", encoding="utf-8")
    monkeypatch.setattr("scripts.evaluate_confirm_ab.PROMPT_DIR", tmp_path)
    with pytest.raises(SystemExit, match="SHA-256"):
        require_prompt("v3")


def test_unapproved_set_stops_before_model(tmp_path):
    path = tmp_path / "draft.yaml"
    path.write_text("status: draft\nquestions:\n- id: e001\n  question: вопрос\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="не утверждён"):
        load_question_set(path)


def test_existing_out_stops_before_model(tmp_path):
    out = tmp_path / "run.json"
    out.write_text("{}", encoding="utf-8")
    args = SimpleNamespace(variant="v1", run=1, out=str(out), dev_file=None)
    with pytest.raises(SystemExit, match="уже есть"):
        prepare_run(args)


def test_v3_report_does_not_change_v2_report(tmp_path):
    v2_md = ROOT / "reports/qa/confirm_ab_20261222.md"
    v2_json = ROOT / "reports/qa/confirm_ab_20261222.json"
    before = {
        "md": hashlib.sha256(v2_md.read_bytes()).hexdigest(),
        "json": hashlib.sha256(v2_json.read_bytes()).hexdigest(),
    }
    stub = {
        "results": [
            {
                "id": "q1",
                "question": "вопрос",
                "decision": "direct",
                "qa_id": "qa001",
                "decision_correct": True,
                "false_direct": False,
                "confirm_called": True,
                "expected_in_candidates": True,
                "matched_kind": "paraphrase",
                "reason": "confirmed",
                "d1": 0.2,
                "expected_decision": "direct",
                "record_correct": True,
            }
        ]
    }
    report = write_confirm_ab([stub, stub, stub], [stub, stub, stub], tmp_path, {"v1": "aaa", "v3": "ccc"}, candidate="v3")
    text = Path(report["path"]).read_text(encoding="utf-8")
    assert "проверяемый вариант: v3" in text
    assert "сумма v3:" in text
    assert "unstable v3:" in text
    assert "v2" not in text
    saved = json.loads(Path(report["path"]).with_suffix(".json").read_text(encoding="utf-8"))
    assert "v3_correct" in saved["verdict"]
    assert "v2_correct" not in saved["verdict"]
    assert hashlib.sha256(v2_md.read_bytes()).hexdigest() == before["md"]
    assert hashlib.sha256(v2_json.read_bytes()).hexdigest() == before["json"]


def test_saved_v1_v2_numbers_unchanged():
    folder = ROOT / "reports" / "qa"
    v1 = [json.loads((folder / f"confirm_ab_v1_run{i}.json").read_text(encoding="utf-8")) for i in (1, 2, 3)]
    v2 = [json.loads((folder / f"confirm_ab_v2_run{i}.json").read_text(encoding="utf-8")) for i in (1, 2, 3)]
    verdict = accept_matched(v1, v2)
    assert verdict["v1_correct"] == 95
    assert verdict["v2_correct"] == 91
    assert verdict["subset_v1"] == 68
    assert verdict["subset_v2"] == 62
    assert verdict["unstable_v1"] == 2
    assert verdict["unstable_v2"] == 2
    assert verdict["accepted"] is False


def test_write_reports_v3_uses_new_names(tmp_path, monkeypatch):
    folder = tmp_path / "reports" / "qa"
    folder.mkdir(parents=True)
    stub = {
        "results": [
            {
                "id": "d001",
                "question": "вопрос",
                "decision": "direct",
                "qa_id": "qa001",
                "decision_correct": True,
                "false_direct": False,
                "confirm_called": True,
                "expected_in_candidates": True,
                "matched_kind": "paraphrase",
                "reason": "confirmed",
                "d1": 0.2,
                "expected_decision": "direct",
                "record_correct": True,
            }
        ]
    }
    for i in (1, 2, 3):
        (folder / f"confirm_ab_v1r_run{i}.json").write_text(json.dumps(stub), encoding="utf-8")
        (folder / f"confirm_ab_v3_run{i}.json").write_text(json.dumps(stub), encoding="utf-8")
    monkeypatch.setattr("scripts.write_confirm_ab_reports.ROOT", tmp_path)
    (tmp_path / "assistant_api" / "prompts").mkdir(parents=True)
    for name in ("qa_confirm_ru_v1.txt", "qa_confirm_ru_v3.txt"):
        src = ROOT / "assistant_api" / "prompts" / name
        (tmp_path / "assistant_api" / "prompts" / name).write_bytes(src.read_bytes())
    v2_md = ROOT / "reports/qa/confirm_ab_20261222.md"
    before = v2_md.read_bytes()
    assert write_reports(["--candidate", "v3", "--set", "dev", "--stamp", "20261222"]) == 0
    assert (folder / "confirm_ab_v3_20261222.md").is_file()
    assert (folder / "dev_band_v3_20261222.md").is_file()
    assert v2_md.read_bytes() == before
    text = (folder / "confirm_ab_v3_20261222.md").read_text(encoding="utf-8")
    assert "проверяемый вариант: v3" in text
    assert "v2" not in text
