import os
import unittest
import sys
import tempfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from assistant_api import settings as module
from assistant_api.settings import SPECS, ConfigError, load_settings, setting_names


class SettingsTests(unittest.TestCase):
    def test_names_match_env_example(self):
        root = Path(__file__).resolve().parents[2]
        text = (root / "env.example").read_text(encoding="utf-8")
        env_vars = {line.split("=", 1)[0] for line in text.splitlines() if line and line[0].isupper()}
        self.assertEqual(set(setting_names()), env_vars)

    def test_bad_enum(self):
        with self.assertRaises(ConfigError):
            load_settings(cli_overrides={"TRACE_MODE": "verbose"})

    def test_cli_priority(self):
        s = load_settings(cli_overrides={"TRACE_MODE": "full"})
        self.assertEqual(s.TRACE_MODE, "full")
        self.assertEqual(s.source_of("TRACE_MODE"), "cli")

    def test_chunker_v2_default_and_empty_context_prefix(self):
        chunker = next(spec for spec in SPECS if spec.name == "CHUNKER_VERSION")
        self.assertEqual(chunker.default, "2")
        s = load_settings(cli_overrides={"SECTION_CONTEXT_PREFIX": ""})
        self.assertEqual(s.SECTION_CONTEXT_PREFIX, "")
        self.assertEqual(s.source_of("SECTION_CONTEXT_PREFIX"), "cli")

    def production_overrides(self, data_dir, **overrides):
        values = {
            "APP_PROFILE": "production",
            "TRAG_DATA_DIR": str(data_dir),
            "REFS_REQUIRE_MAPPED": True,
            **overrides,
        }
        return values

    def test_production_profile_requires_both_caches(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = load_settings(cli_overrides=self.production_overrides(tmp))
            self.assertTrue(settings.EXACT_CACHE_ENABLED and settings.SEMANTIC_CACHE_ENABLED)
            for name in ("EXACT_CACHE_ENABLED", "SEMANTIC_CACHE_ENABLED"):
                with self.assertRaisesRegex(ConfigError, name):
                    load_settings(cli_overrides=self.production_overrides(tmp, **{name: False}))

    def test_removed_layers_warn_once_or_fail(self):
        module._warned_removed.clear()
        old = {"QA_LAYER_ENABLED": "false", "NORMS_MODE": "off", "QA_TOP_K": "5", "LOG_QA_CANDIDATES": "true"}
        with mock.patch.dict(os.environ, old), self.assertLogs(module.logger, "WARNING") as logs:
            load_settings()
            load_settings()
        self.assertEqual(len(logs.output), 1)
        for name in old:
            self.assertIn(name, logs.output[0])
        for name, value in (("QA_LAYER_ENABLED", "true"), ("NORMS_MODE", "full")):
            with self.assertRaisesRegex(ConfigError, "удалён в 1.6.0"):
                load_settings(cli_overrides={name: value})
            with mock.patch.dict(os.environ, {name: value}), self.assertRaisesRegex(ConfigError, name):
                load_settings()

    def test_production_rejects_mutable_data_inside_project(self):
        project_data = Path(__file__).resolve().parents[2] / "data"
        with self.assertRaisesRegex(ConfigError, "TRAG_DATA_DIR"):
            load_settings(cli_overrides=self.production_overrides(project_data))

    def test_retriever_weights_and_summary_time_are_validated(self):
        with self.assertRaisesRegex(ConfigError, "RETRIEVER_SEMANTIC_WEIGHT"):
            load_settings(cli_overrides={"RETRIEVER_SEMANTIC_WEIGHT": 0.8})
        with self.assertRaisesRegex(ConfigError, "ADMIN_SUMMARY_TIME"):
            load_settings(cli_overrides={"ADMIN_SUMMARY_TIME": "25:00"})


if __name__ == "__main__":
    unittest.main()
