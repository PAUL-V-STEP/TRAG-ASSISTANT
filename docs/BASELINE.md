# Проверка базового коммита

Дата: 2026-12-19.

## Окружение

- Windows 10;
- Python 3.11, отдельный `.venv`;
- коммит `3acc16d6d8cfe6ec2800d09ff0535bafc2d28d8f`;
- сетевые и платные вызовы не выполнялись.

## Команда

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Для исходных модульных тестов установлены минимальные зависимости: `pytest`, `python-dotenv`, `pydantic>=2,<3`, `pyyaml`, `rapidfuzz`.

## Результат до изменений

```text
1 failed, 19 passed in 1.10s
FAILED tests/normalization/test_intent_and_gate.py::GateTests::test_list_to_types_standalone
AssertionError: True is not false
```

Тест ожидает, что вопрос «Перечислите виды технического обслуживания автолифта.» не требует истории даже при её наличии; базовая `needs_history()` возвращает `True`.

По разделу 2.1 ТЗ 1.3.2 этот результат требует пересмотра трудоёмкости. Ошибка не скрывается и не считается пройденной базовой проверкой.

## Ограничения текущей проверки

- Полный исходный `requirements.txt` не использовался: он содержит запрещённые новой редакцией `sentence-transformers` и транзитивный PyTorch.
- Linux-проверка, smoke-тесты ProxyAPI и RAGAS ещё не выполнялись.
- Проверка истории и versionable-файлов `gitleaks 8.30.1` выполнена 2026-12-19, утечек не найдено; см. `docs/SECURITY.md`. Публикация не выполнялась.
