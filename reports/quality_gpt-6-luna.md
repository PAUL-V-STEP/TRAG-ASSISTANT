# Q-A качество TRAG — gpt-6-luna

Дата UTC: 2026-12-21T14:02:19.071025+00:00
Модель: `openai/gpt-6-luna`, reasoning_effort=`none`
index_version: `a7a044118a60`
Запуск: `06da0db6-0eae-4aee-bb5b-f5cd2a25a74b`
memory_isolation=per_item

**Пройдено: 90 / 94**
**Порог 87/94: не пройден**
Доля direct среди match: 52.00%
Ошибок contrast: 1; ошибок no_match: 0

QA_HYBRID_NUMBER_CHECK: `true`
Доля no_context/decision=none: 0.20212765957446807
Среднее время запроса, мс: 1187.0013446859184
Средняя фактическая/расчётная стоимость запроса, ₽: 0.014531914893617022
Средняя сумма по бюджетному ledger, ₽: 0.014531914893617022
Платных вызовов: 139; unknown стоимости: 0

## Непройденные тесты

- `t004`: decision=hybrid, got=qa025, reason=confirm_switch
- `t014`: decision=none, got=None, reason=above_hybrid
- `c08b`: decision=hybrid, got=qa015, reason=slot_extra
- `dg3`: decision=none, got=None, reason=above_hybrid

Порог 87/94 — учебный критерий приёмки ТЗ 1.3.2.
Стоимость unknown не считается фактическим нулём; для неё отдельно показан ledger-резерв.
