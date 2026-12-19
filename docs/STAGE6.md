# Этап 6 — финальные инструменты и приёмка

Дата: 2026-12-19.

## Реализовано

- `assistant_api/quality.py` и `scripts/quality_qa.py`: прогон ровно 94 Q-A тестов, порог 87/94, `QA_HYBRID_NUMBER_CHECK`, доля `no_context`, среднее время и стоимость/ledger-резерв, Markdown и JSON отчёты.
- Финальный RAGAS-runner из этапа 3 сохранён: явные судья/embeddings, `origin=eval`, проверка NaN/пропусков и отчёт с ограничениями.
- `deploy/trag-bot.service`: отдельный пользователь, production venv, `Restart=on-failure`, `MemoryMax=800M`, ограниченная запись только в каталог данных.
- `deploy/trag-backup.service`, `.timer`, `run-backup.sh`: согласованная остановка/возврат службы и ежедневный backup.
- `deploy/check_install.sh`: проверка TRAG, существующих сайтов, портов, Caddy и ufw без их изменения.
- `scripts/memory_check.py`: production-проверка импорта, готового индекса и серии запросов с порогом 800 MiB.
- `scripts/restore_backup.py`: `integrity_check`, verify-only и восстановление только в пустой каталог.
- `docs/DEPLOY.md`: установка, временный Linux test venv, индекс, память, systemd, обновление, backup, восстановление и независимость сайтов.
- `docs/SECURITY.md`: проверка истории и versionable-файлов `gitleaks 8.30.1`, утечек не найдено.
- `docs/ACCEPTANCE.md`: полный статус критериев, внешние блокеры и принятые риски.

## Проверки

```text
tests/stage6: 6 passed
полный прогон: 155 passed, 1 failed in 94.95s
pip check: OK
bash -n deploy/*.sh: OK
gitleaks history/versionable files: no leaks found
```

Synthetic 94-case тесты подтверждают возврат успеха при 94/94 и отказа при 86/94. Они не являются измерением качества реальной модели. Восстановление проверено на реальной локальной SQLite/Chroma копии, а не на production VPS.

Единственный сбой — исходный `GateTests.test_list_to_types_standalone`, см. `docs/BASELINE.md`.

## Внешняя приёмка

Реальные Q-A и RAGAS запущены после настройки ключей. Q-A **84/94** и RAGAS **0,6833** не прошли пороги. Основной индекс `d2dcc6e5ac8c` построен (`ready`, 71 фрагмент), Q-A индекс — 200 векторов; smoke chat/embeddings/balance/ledger успешен. Фактический расход — 0,8263 ₽, `unknown=0`, `estimated=0`.

Telegram, Ubuntu/VPS, production memory и production restore по-прежнему не выполнялись. Публикация репозитория также не производилась. Проект не объявляется принятым; подробная матрица и ссылки на отчёты — в `docs/ACCEPTANCE.md`.
