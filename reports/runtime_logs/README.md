# Экспорт рабочих журналов

Дата экспорта: 26.12.2026.

Файлы получены командой:

```powershell
.\.venv\Scripts\python.exe scripts\export_runtime_logs.py
```

Содержимое:

- `app.log`, `pipeline.jsonl`, `qa_layer.jsonl` — sanitized-копии рабочих файлов;
- `requests_db/*.jsonl` — экспорт таблиц журнала запросов, LLM-вызовов, Q-A candidates, retrieval, ledger и incidents;
- `index_registry_db/*.jsonl` — экспорт версий индекса, частей, разделов, ссылок, вызовов и alerts;
- `ragas_1424_run.log` — журнал незавершённого прогона RAGAS 26.12.2026;
- `ragas_50_20261226_run2.log` — журнал полного прогона RAGAS на 50 вопросах 26.12.2026;
- `ragas_partial_612bc729-ed71-4c32-9f2d-53e1137bfc92.jsonl` — частичные оценки того же полного прогона.

Снимок включает прогоны этапа 5 от 21.12.2026 и прогоны RAGAS 26.12.2026. Сырые файлы `logs/` в Git не входят; сюда положены очищенные копии.

Сырые `requests.db`, резервная копия `logs/requests.db.pre-repair-20261221` и `index_registry.sqlite` не публикуются. Из экспорта удалены или замаскированы API-ключи, bearer-токены, Telegram-токены и Telegram user/chat/admin IDs. Вопросы и ответы по руководству сохранены для воспроизводимости анализа.

Экспорт является снимком на дату создания commit, а не живым обновляемым журналом.
