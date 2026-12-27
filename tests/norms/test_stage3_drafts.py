from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("stage3_drafts", ROOT / "scripts" / "stage3_drafts.py")
stage3 = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
sys.modules["stage3_drafts"] = stage3
SPEC.loader.exec_module(stage3)


def test_canned_checks_pass():
    stage3.canned_checks()


def test_cap_stops_before_the_call():
    assert stage3.CAP_RUB == 4.06
    assert round(4.0 + 0.07, 4) > stage3.CAP_RUB
