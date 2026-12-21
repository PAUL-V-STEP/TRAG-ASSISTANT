"""Локальная проверка текущего дерева и Git-истории на секреты без их вывода."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from assistant_api.settings import PROJECT_ROOT, load_settings

PATTERNS = {
    "private_key_block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "generic_secret_key": re.compile(r"\b(?:sk|sk-proj|sk-ant|apikey|api-key|key)-[A-Za-z0-9_-]{16,}\b", re.I),
    "bearer_token": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.I),
    "telegram_token": re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{12,}\b"),
}
HISTORY_REGEX = (
    r"(-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    r"\b(sk|sk-proj|sk-ant|apikey|api-key|key)-[A-Za-z0-9_-]{16,}|"
    r"Bearer[[:space:]]+[A-Za-z0-9._~+/=-]{16,}|"
    r"\b[0-9]{6,}:[A-Za-z0-9_-]{20,})"
)


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=PROJECT_ROOT,
        capture_output=True,
        check=False,
    )


def current_files() -> list[Path]:
    result = git("ls-files", "--cached", "--others", "--exclude-standard", "-z")
    if result.returncode:
        raise RuntimeError("git ls-files failed")
    return [
        PROJECT_ROOT / item.decode("utf-8")
        for item in result.stdout.split(b"\0")
        if item
    ]


def configured_secrets() -> list[str]:
    settings = load_settings()
    return [
        str(value)
        for name, value in settings.values.items()
        if name.endswith(("_KEY", "_TOKEN", "_SECRET", "_PASSWORD"))
        and value and len(str(value)) >= 8
    ]


def main() -> int:
    findings: list[dict] = []
    files = current_files()
    secrets = configured_secrets()
    for path in files:
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw[:1000]:
            continue
        text = raw.decode("utf-8", errors="ignore")
        for secret in secrets:
            if secret in text:
                findings.append({"scope": "current", "file": path.relative_to(PROJECT_ROOT).as_posix(), "rule": "configured_secret"})
        for line_no, line in enumerate(text.splitlines(), 1):
            for name, pattern in PATTERNS.items():
                if pattern.search(line):
                    findings.append({"scope": "current", "file": path.relative_to(PROJECT_ROOT).as_posix(), "line": line_no, "rule": name})

    revisions_result = git("rev-list", "--all")
    revisions = revisions_result.stdout.decode("ascii", errors="ignore").split()
    if revisions:
        for secret in secrets:
            result = git("grep", "-l", "-F", secret, *revisions)
            if result.returncode == 0 and result.stdout.strip():
                findings.append({"scope": "history", "rule": "configured_secret"})
        result = git("grep", "-l", "-E", HISTORY_REGEX, *revisions)
        if result.returncode == 0 and result.stdout.strip():
            findings.append({"scope": "history", "rule": "generic_pattern"})

    report = {
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "scanner": "scripts/secret_scan.py (local equivalent; gitleaks unavailable)",
        "current_files_scanned": len(files),
        "revisions_scanned": len(revisions),
        "configured_values_checked": len(secrets),
        "findings": findings,
    }
    out = PROJECT_ROOT / "reports" / "secret_scan_20261220.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [
        "# Проверка секретов перед публикацией",
        "",
        f"- Дата UTC: {report['date_utc']}",
        "- Сканер: `scripts/secret_scan.py` (локальный эквивалент; gitleaks недоступен)",
        f"- Текущих файлов проверено: {len(files)}",
        f"- Git-ревизий проверено: {len(revisions)}",
        f"- Фактических значений секретов проверено без вывода: {len(secrets)}",
        f"- Находок: {len(findings)}",
        "",
        "Проверены типовые API/bearer/Telegram/JWT ключи, приватные блоки и фактические значения из локальной конфигурации.",
        "Содержимое возможных секретов в отчёт не выводится.",
        "",
    ]
    if findings:
        md.append("## Находки\n")
        md.append("```json\n" + json.dumps(findings, ensure_ascii=False, indent=2) + "\n```")
    (PROJECT_ROOT / "reports" / "secret_scan_20261220.md").write_text("\n".join(md), encoding="utf-8")
    print(json.dumps({"files": len(files), "revisions": len(revisions), "findings": len(findings)}))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
