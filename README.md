# TRAG-ассистент АЛ 3У-М6

Развитие проекта `RAG-ASSISTENT` по техническому обслуживанию автолифта **АЛ 3У-М6**. Рабочий пакет — `assistant_api/`; каталог `assistant_giga/` не изменяется.

## Ветка `feature/trag-1.4.12` — закрыта 28.12.2026

Работа на ветке закончена. В `main` не слита. Пакет закрытия: [docs/vetka-feature-trag-1.4.12/README.md](docs/vetka-feature-trag-1.4.12/README.md). Состояние: [docs/STATE.md](docs/STATE.md).

Этап 5 по ТЗ 1.5.8 выполнен локально, без бота. 100 вопросов DEV2: полное покрытие 63, частичное 11, не найдено 26. Все 65 вопросов с полным покрытием получили нужные нормы среди 80 переданных. Путь норм стоит 0,404 ₽ на вопрос, чистый RAG — 0,068 ₽. В 8 ответах из 100 запрошенного сведения нет, а RAG не вызывался. Цель использовать Q-A как оптимизатор RAG на новых вопросах этого руководства не достигнута: оценка около 15%. Пропуск RAG безопасен для точных повторов и утверждённых формулировок.

Действующий источник требований: **[ТЗ TRAG-ассистента 1.3.2](docs/TZ-TRAG-1.3.2.md)**.

> Кодовая реализация этапов 0–6 завершена. Полный локальный прогон: 155 passed, 1 задокументированный исходный сбой. Реальные проверки выполнены: Q-A **84/94** и RAGAS **0,6833** — оба результата ниже порогов. Поэтому проект **не считается принятым**. См. `docs/ACCEPTANCE.md` и отчёты в `reports/`.

## Отличия от RAG-ASSISTENT

- все рабочие chat- и embeddings-вызовы выполняются через единый клиент **ProxyAPI**;
- генерация и нормализация используют только `openai/gpt-6-luna` с `reasoning_effort=none`;
- embeddings используют `openai/text-embedding-3-small`, без передачи параметра `dimensions`;
- SDK создаётся с `max_retries=0`; повторы 429/5xx и сетевых таймаутов выполняет только приложение;
- пачки embeddings ограничены 100 фрагментами и 50 000 входными токенами;
- production- и dev-зависимости разделены, PyTorch и `sentence-transformers` исключены;
- добавляются бессрочный журнал, расходный ledger, Telegram-бот и эксплуатационная документация по этапам ТЗ.

## Требования

- Python 3.11;
- Windows 10/11 для разработки;
- Ubuntu 24.04 для эксплуатации;
- отдельный ключ ProxyAPI с разрешением **«Запрос баланса»** для последующих этапов.

## Установка на Windows (PowerShell)

Выполнять из корня репозитория:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
Copy-Item env.example .env
```

Для модульных тестов и локальной оценки качества:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
```

## Установка на Linux

```bash
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
cp env.example .env
```

Production-окружение должно содержать только `requirements.lock`. Dev-зависимости и реальный RAGAS-судья на VPS не используются. Проверка lock-файлов на Ubuntu 24.04 ещё не выполнена.

## Настройка ProxyAPI

В локальном `.env`:

```dotenv
PROXYAPI_API_KEY=заполнить_локально
LLM_PROVIDER=proxyapi
PROXYAPI_BASE_URL=https://api.proxyapi.ru/v1
LLM_MODEL=openai/gpt-6-luna
NORMALIZER_MODEL=openai/gpt-6-luna
LLM_REASONING_EFFORT=none
EMBEDDING_MODEL=openai/text-embedding-3-small
```

`env.example` не содержит реальных секретов. `.env`, `env/*.env`, базы, кеши и журналы исключены через `.gitignore`.

`OPENAI_API_KEY` предназначен только для будущего локального `evaluate_ragas.py` и не нужен рабочему конвейеру. На VPS он не размещается.

## Каталог данных

`TRAG_DATA_DIR` задаёт общий корень рабочих данных. Относительные `REQUEST_LOG_DB`, `INDEX_REGISTRY_DB`, `CACHE_DIR`, `APP_LOG_FILE`, `PIPELINE_LOG_FILE`, `TRACE_FILE`, `CHROMA_DIR` и каталоги отчётов разрешаются от него, независимо от текущего каталога запуска. Абсолютные пути используются без изменений.

Пример для VPS, который будет использоваться в документации развёртывания:

```dotenv
TRAG_DATA_DIR=/var/lib/trag-assistant
REQUEST_LOG_DB=logs/requests.db
INDEX_REGISTRY_DB=data/index_registry.sqlite
CHROMA_DIR=data/chroma_db
CACHE_DIR=cache
APP_LOG_FILE=logs/app.log
PIPELINE_LOG_FILE=logs/pipeline.jsonl
```

База знаний `DATA_FILE` и исходные YAML-файлы остаются файлами проекта, а не эксплуатационными данными.

## Версионированный индекс

При обычном запуске приложение вычисляет `index_version` из `kb_version`, провайдера, модели и размерности embeddings, версии и параметров chunker. Используется только запись реестра со статусом `ready` и коллекция `kb__<index_version>` с совпадающими метаданными.

Отсутствие записи, статус `building`, потеря реестра или несовпадение метаданных останавливают приложение. Автоматического создания или перезаписи индекса нет.

Явная пересборка:

```powershell
# Windows; выполняет платные embeddings через ProxyAPI
.\.venv\Scripts\python.exe -m assistant_api.app --rebuild-index
```

```bash
# Linux; выполняет платные embeddings через ProxyAPI
.venv/bin/python -m assistant_api.app --rebuild-index
```

Команда удаляет и создаёт заново только вычисленную версию текущей конфигурации. Другие версии не затрагиваются. После любого сбоя версия остаётся `building` и не используется.

Реестр находится в `INDEX_REGISTRY_DB`. `chunk_id` стабилен при повторной нарезке и сдвиге offsets; дубликаты получают суффиксы `-2`, `-3` и т. д.

## Кеш cache_v2

Файл создаётся как `CACHE_DIR/CACHE_INDEX_PREFIX<index_version>.db`. Старый кеш не читается и не мигрируется. Записи разных моделей, нормализаторов, промптов и версий постобработки имеют разные полные ключи и не перезаписывают друг друга.

`CACHE_TTL_S=0` снимает общий срок жизни; `SEMANTIC_CACHE_TTL_S=0` снимает дополнительный semantic TTL. При ненулевых значениях semantic hit должен пройти оба ограничения.

## Запуск консоли

```powershell
# Windows
.\.venv\Scripts\python.exe -m assistant_api.app --trace full
```

```bash
# Linux
.venv/bin/python -m assistant_api.app --trace full
```

Для консольного Q-A в `.env`: `QA_LAYER_ENABLED=true` и `QA_MODE=full`.

Пакетный режим сохраняет базовый интерфейс:

```powershell
.\.venv\Scripts\python.exe -m assistant_api.batch --input assistant_api\data\qa\qa_tests.yaml --format yaml
```

Платные прогоны не выполняются автоматически установкой или тестами.

## Журнал, расходы и один процесс

`REQUEST_LOG_ENABLED=true` по умолчанию. Журнал `REQUEST_LOG_DB` хранит запросы, вызовы, фрагменты и Q-A кандидатов бессрочно. При ненулевых бюджетах или пользовательских квотах журнал обязателен; отключение допускается только для локальных console/batch при нулевых бюджетах и квотах.

Перед каждой попыткой ProxyAPI создаётся резерв по `config/prices.yaml` и `PRICE_SAFETY_FACTOR=1.2`. После ответа выполняется settlement. Суточные и месячные агрегаты сохраняются в SQLite и восстанавливаются после перезапуска. Если стоимость неизвестна, в бюджете сохраняется полный резерв.

Основные параметры:

```dotenv
BUDGET_DAILY_RUB=100
BUDGET_MONTHLY_RUB=1000
PRICE_SAFETY_FACTOR=1.2
DISPLAY_TZ=Europe/Moscow
```

На одном `TRAG_DATA_DIR` разрешён только один процесс console, batch, Telegram, qa_tool, eval или пересборки. Блокировка `<TRAG_DATA_DIR>/trag.run.lock` удерживается ОС и снимается даже при аварийном завершении. Второй процесс завершается с кодом **75** и диагностикой режима/PID. На VPS перед ручными режимами службу необходимо остановить; подробная процедура описана в `docs/DEPLOY.md`.

Полная CSV-выгрузка:

```powershell
.\.venv\Scripts\python.exe scripts\export_logs.py --out logs\requests.csv
```

Отчёт retrieval:

```powershell
.\.venv\Scripts\python.exe scripts\retrieval_report.py --index-version <index_version>
```

При аварийном завершении незавершённые запросы становятся `abandoned`, а оставшиеся резервы учитываются по детальной записи или как `unknown` с сохранением резерва. Отсутствие детали не обнуляет расход.

## Проверка без сети

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Базовый коммит до изменений дал **19 passed, 1 failed**. Исходный сбой `GateTests.test_list_to_types_standalone` зафиксирован в [docs/BASELINE.md](docs/BASELINE.md); он не скрыт и не считается пройденной проверкой. Изменение алгоритма нормализации для его исправления требует отдельного решения, поскольку раздел 17 ТЗ ограничивает такие изменения.

Новые тесты ProxyAPI используют заглушки и не выполняют сетевых или платных вызовов.

## Telegram-бот

Минимальная конфигурация в локальном `.env`:

```dotenv
APP_MODE=telegram
TG_BOT_TOKEN=заполнить_локально
TG_ADMIN_IDS=123456789
TG_ALLOWED_IDS=
TG_MAX_CONCURRENCY=1
TG_USER_DAILY_LIMIT=10
TG_USER_RATE_PER_MIN=5
TG_SESSION_TTL_S=3600
TG_SHOW_SOURCE=true
```

`TG_ADMIN_IDS` обязателен и содержит хотя бы один числовой ID. Пустой `TG_ALLOWED_IDS` открывает бота всем; в этом случае оба бюджета должны быть больше нуля. Для Telegram журнал обязателен.

Запуск:

```powershell
.\.venv\Scripts\python.exe -m assistant_api.telegram_bot
```

или:

```powershell
.\.venv\Scripts\python.exe -m assistant_api.app
```

Во втором случае используется `APP_MODE=telegram`. Работает long polling, новые порты не открываются.

| Команда | Доступ и действие |
|---|---|
| `/start`, `/help` | назначение и примеры |
| `/reset` | новая сессия и очистка памяти чата |
| `/stats` | личная статистика по всем сессиям |
| `/logs` | CSV только своих записей, до 5000 строк и 10 МБ |
| `/stats_all` | общая статистика, только администраторы |
| `/balance` | свежая проверка баланса и местные расходы, только администраторы |
| `/trace` | trace последнего запроса своего чата, только администраторы |

Одна глобальная очередь обрабатывает вопросы последовательно. Квоты сохраняются в SQLite после перезапуска. Команды квоту не расходуют. Не запускайте Telegram одновременно с console/batch/eval на том же `TRAG_DATA_DIR`.

## Коды ошибок по ТЗ 1.3.2

| Код | Назначение |
|---|---|
| `TRAG-101` / `TRAG-102` | исчерпан суточный / месячный бюджет |
| `TRAG-201` / `TRAG-202` / `TRAG-203` | 402: недостаточно средств / бюджет ключа / неизвестная причина |
| `TRAG-301` | 429 после всех повторов |
| `TRAG-302` | 5xx, таймаут или сетевая ошибка после повторов |
| `TRAG-303` | 401/403, недействительный ключ или нет доступа |
| `TRAG-401` | недоступен обязательный журнал или расходный учёт |
| `TRAG-402` | критическое заполнение диска |
| `TRAG-501` / `TRAG-502` | поминутная / суточная квота пользователя |
| `TRAG-901` | прочая внутренняя ошибка |

Полный пользовательский сценарий этих кодов реализуется на этапах 3–4; классификация ошибок единого клиента уже находится в `assistant_api/llm_client.py`.

## Баланс, уведомления и диск

Для проверки баланса у отдельного ProxyAPI-ключа должно быть включено разрешение **«Запрос баланса»**. Проверка выполняется при запуске, каждые 900 секунд, после 402 и при `/balance`.

```dotenv
BALANCE_LOW_RUB=200
BALANCE_CRITICAL_RUB=50
BALANCE_HYSTERESIS_RUB=20
BALANCE_ALERT_REPEAT_S=21600
BUDGET_WARN_SHARE=0.8
DISK_WARN_SHARE=0.8
DISK_CRITICAL_SHARE=0.9
DISK_CHECK_INTERVAL_S=900
```

`low` и `critical` только уведомляют. После 402 запрет сохраняется в SQLite и снимается при балансе строго выше 50 ₽ и неисчерпанном бюджете ключа. После 401/403 модели действует `TRAG-303` до перезапуска.

При заполнении диска от 90% вопросы получают `TRAG-402` без записей в SQLite/JSONL/trace. Приём возобновляется автоматически только при снижении ниже 80%. Уведомления о диске отправляются только при смене состояния.

## Backup и размер данных

Перед backup остановите службу, чтобы согласованно скопировать Chroma и получить блокировку каталога:

```bash
sudo systemctl stop trag-bot
/opt/trag-assistant/.venv/bin/python /opt/trag-assistant/scripts/backup.py
sudo systemctl start trag-bot
```

SQLite копируется через online backup. Перед копированием проверяется свободное место; при критическом диске или недостатке места копия не создаётся. Хранятся 7 ежедневных копий и месячные копии бессрочно. RPO — до 24 ч, RTO — до 2 ч; копии остаются на том же VPS.

Отчёт о размерах:

```powershell
.\.venv\Scripts\python.exe scripts\storage_report.py
```

## Режим прямого ответа

`QA_DIRECT_MODE=confirmed` — рабочий режим: прямой ответ выдаётся только после `qa_confirm` и только текстом проверенной записи. `distance` оставлен для сравнительных прогонов и в production запрещён. Аварийное отключение прямых ответов, без пересборки индекса:

```powershell
$env:QA_DIRECT_MODE = "off"
```

После отметки `false_direct` в пакете `qa_tool review direct` сводка 9.7 сообщает о нём. Переключение в `off` меняет только решение Q-A.

## Промпт подтверждения

Рабочий вариант — v3: `QA_CONFIRM_SHOW_MATCHED=true`, `QA_CONFIRM_MATCHED_PROMPT_VERSION=3`. Модель видит перефразировку, по которой найдена запись. Откат на v1 — `QA_CONFIRM_SHOW_MATCHED=false` в `.env` и перезапуск. Индекс и коллекцию Q-A пересобирать не нужно.

## Второй шаг поиска по пунктам ответа

`QA_ITEM_ROWS=off` — рабочее значение до принятия по прогонам. `facts` включает поиск по пунктам поля `facts`, если обычный поиск не нашёл записи; ответ по такой записи не выше `hybrid`. После включения выполните `qa_tool build` и перезапуск: пункты хранятся в отдельной коллекции. Откат — `QA_ITEM_ROWS=off` и перезапуск, пересборка не нужна.

## Финальный Q-A прогон

После построения `ready`-индекса и настройки ProxyAPI:

```powershell
.\.venv\Scripts\python.exe scripts\quality_qa.py
```

Runner выполняет 94 теста через общий журнал и ledger. Успех — не менее 87/94. Отчёты: `TRAG_DATA_DIR/reports/quality_gpt-6-luna.md` и `.json`. При непрохождении возвращается ненулевой код. Фактический результат текущей среды: **84/94, порог не пройден**.

## Локальная оценка RAGAS

Требуется готовый `ready`-индекс, отдельный ProxyAPI key и локальный `OPENAI_API_KEY`. Ответы TRAG оплачиваются через ProxyAPI и входят в местные лимиты; судья оплачивается отдельно в OpenAI.

```powershell
.\.venv\Scripts\python.exe -m assistant_api.evaluate_ragas
```

Результат сохраняется как `TRAG_DATA_DIR/reports/ragas_gpt-6-luna.md`. Набор — 50 вопросов из `assistant_api/data/qa/ragas_cases.yaml` (ТЗ 1.4.24, 5.5.1). Успех — конечные числовые метрики всех 50 вопросов, среднее не ниже 0,7, ожидаемый раздел не менее чем у 45, все факты не менее чем у 43, для r01–r05 — 5 из 5, ошибочных `no_context` нет. `NaN`, пропуск или ошибка судьи означают незавершённый прогон. Результат первого прогона на прежних 5 вопросах: **0,6833, порог не пройден**; на 50 вопросах прогона ещё не было. На VPS реальный судья не запускается.

## Документация

- [Развёртывание на VPS](docs/DEPLOY.md)
- [Проверка секретов](docs/SECURITY.md)
- [ТЗ 1.3.2](docs/TZ-TRAG-1.3.2.md)
- [Проверка базового коммита](docs/BASELINE.md)
- [Отчёт по этапу 2](docs/STAGE2.md)
- [Отчёт по этапу 3](docs/STAGE3.md)
- [Отчёт по этапу 4](docs/STAGE4.md)
- [Отчёт по этапу 5](docs/STAGE5.md)
- [Отчёт по этапу 6](docs/STAGE6.md)
- [Итоговая приёмка](docs/ACCEPTANCE.md)
- [История изменений](CHANGELOG.md)
- [Описание исходного конвейера](assistant_api/README.md)

Публикация репозитория, smoke-тесты ProxyAPI, оценка RAGAS и развёртывание на VPS выполняются отдельно после готовности соответствующих этапов и проверки истории на секреты.
