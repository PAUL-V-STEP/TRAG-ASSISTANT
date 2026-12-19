from __future__ import annotations

from datetime import datetime, timezone

import pytest

from assistant_api.context import RequestContext
from assistant_api.request_log import RequestLog
from assistant_api.settings import load_settings


@pytest.fixture
def fixed_clock():
    return lambda: datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def stage3_settings(tmp_path):
    def factory(**overrides):
        return load_settings(
            cli_overrides={
                "TRAG_DATA_DIR": str(tmp_path),
                "PROXYAPI_API_KEY": "sk-test-secret",
                **overrides,
            }
        )
    return factory


@pytest.fixture
def request_log(stage3_settings, fixed_clock):
    return RequestLog(stage3_settings(), clock=fixed_clock)


@pytest.fixture
def context():
    return RequestContext(request_no=1, session_id="console:test")


class EmptyIndexRegistry:
    def find_call_by_ledger_id(self, ledger_id):
        return None


@pytest.fixture
def empty_index_registry():
    return EmptyIndexRegistry()
