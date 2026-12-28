"""Наборы вопросов сохраняются байт в байт, приёмочный H3 не пересекается с остальными."""

import hashlib

import pytest
import yaml

from assistant_api.evaluation.facts import fact_norm
from assistant_api.settings import PROJECT_ROOT

QA = PROJECT_ROOT / "assistant_api/data/qa"
SETS = {
    "qa_tests.yaml": "50bdb797cbfe830d74cd12e55a5cfc9a6d17b8c2aec41b94ab93ed3c933d36a5",
    "qa_dev.yaml": "ebbb4e1291316e654eecd306846a0f318fe4446d3bbd5e3ef8b943c0281290a6",
    "qa_dev2.yaml": "2a3a86a2e26592c2a083494babb8f254135aab39609715690fd2c46779d5e2e1",
    "qa_dev_ext.yaml": "325b9276834142cfc63952ad61e0cb355003019a16580155ace7aa9682963a23",
    "qa_holdout.yaml": "141fc095ebe00502fb9570aada23c0109421b317b3cb03eeab9c579264e616de",
    "qa_holdout2.yaml": "8b3226e911646907d999a77b63f43ce21e4fab9aa5ab768f9baab26372774a39",
    "qa_holdout3.yaml": "fc98cde8206ebaa338031405622b4b70e9f12a69fd0b0d57590a95193de95934",
    "qa_holdout_draft.yaml": "56a5333931a6ebc5cde4930f87dc6b01adaee3d37d337c36df4d0541ff3c818a",
    "ragas_cases.yaml": "11e06073dacebc8340382f6cc725712a27f5475a5194598b8bb81fff8895d286",
}


@pytest.mark.parametrize("name", SETS)
def test_question_set_is_unchanged(name):
    assert hashlib.sha256((QA / name).read_bytes()).hexdigest() == SETS[name]


def test_h3_does_not_repeat_other_sets():
    def questions(name):
        data = yaml.safe_load((QA / name).read_text(encoding="utf-8"))
        rows = data.get("questions") or data.get("tests") or data.get("cases")
        return {fact_norm(row["question"]) for row in rows}

    h3 = questions("qa_holdout3.yaml")
    assert len(h3) == 50
    for name in set(SETS) - {"qa_holdout3.yaml", "qa_holdout_draft.yaml"}:
        assert h3.isdisjoint(questions(name)), name
