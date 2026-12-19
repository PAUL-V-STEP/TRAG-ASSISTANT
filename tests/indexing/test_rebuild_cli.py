from __future__ import annotations

from assistant_api import app
from assistant_api.settings import load_settings


def test_rebuild_index_command_exits_after_selected_rebuild(monkeypatch, tmp_path, capsys):
    calls = []

    class FakePipeline:
        def __init__(self, **kwargs):
            calls.append(kwargs)
            self.index_version = "abc123"

    monkeypatch.setattr(app, "RAGPipeline", FakePipeline)
    monkeypatch.setattr(
        app,
        "load_settings",
        lambda **_: load_settings(cli_overrides={"TRAG_DATA_DIR": str(tmp_path)}),
    )
    monkeypatch.setenv("PROXYAPI_API_KEY", "not-a-real-key")
    assert app.main(["--rebuild-index"]) == 0
    assert calls[0]["rebuild_index"] is True
    assert "abc123" in capsys.readouterr().out
