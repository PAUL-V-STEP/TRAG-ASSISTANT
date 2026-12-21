# Экспорт рабочих журналов

Дата экспорта: 21.12.2026.

Файлы получены командой:

```powershell
.\.venv\Scripts\python.exe scripts\export_runtime_logs.py
```

Содержимое:

- `app.log`, `pipeline.jsonl`, `qa_layer.jsonl` — sanitized-копии рабочих файлов;
- `requests_db/*.jsonl` — экспорт таблиц журнала запросов, LLM-вызовов, Q-A candidates, retrieval, ledger и incidents;
- `index_registry_db/*.jsonl` — экспорт версий индекса, частей, разделов, ссылок, вызовов и alerts.

Снимок включает прогоны этапа 5 от 21.12.2026: `qa_tests.yaml`, RAGAS, H1 и H2. В журнале запросов на момент экспорта 1879 строк, схема 6.

Сырые `requests.db`, резервная копия `logs/requests.db.pre-repair-20261221` и `index_registry.sqlite` не публикуются. Из экспорта удалены или замаскированы API-ключи, bearer-токены, Telegram-токены и Telegram user/chat/admin IDs. Вопросы и ответы по руководству сохранены для воспроизводимости анализа.

Экспорт является снимком на дату создания commit, а не живым обновляемым журналом.
