# Развёртывание TRAG-ассистента на VPS

Целевая среда: существующий REG.RU VPS, Ubuntu 24.04, 2 vCPU, 2 ГБ RAM. На сервере уже работают hwstud.ru и ai-and-hi.ru. Их systemd-юниты, Caddy и ufw не изменяются. Docker, webhook и FastAPI для TRAG не используются; новые порты не открываются.

## 1. Предварительные условия

- Публичный репозиторий `PAUL-V-STEP/TRAG-ASSISTANT` опубликован, история проверена на секреты.
- Есть отдельный ProxyAPI-ключ TRAG с разрешением **«Запрос баланса»**. Ключ не совпадает с ключом hwstud.ru.
- Есть Telegram token и хотя бы один числовой `TG_ADMIN_IDS`.
- `OPENAI_API_KEY` на VPS отсутствует: реальный RAGAS-судья там не запускается.
- Есть Python 3.11 и свободное место для кода, venv, Chroma, журнала и копий.
- Финальные Q-A/RAGAS проверки пройдены на машине разработчика.

Проверьте версию Python до установки. Если Python 3.11 отсутствует, остановитесь и согласуйте способ установки; не заменяйте системный Python Ubuntu.

```bash
python3.11 --version
df -h /var/lib
free -h
```

## 2. Базовая проверка существующих сервисов

До установки сохраните доказательства исходного состояния:

```bash
curl -fsS -o /dev/null -w 'hwstud.ru %{http_code}\n' https://hwstud.ru/
curl -fsS -o /dev/null -w 'ai-and-hi.ru %{http_code}\n' https://ai-and-hi.ru/
systemctl list-unit-files --type=service > /tmp/trag-systemd-before.txt
ss -ltnp > /tmp/trag-ports-before.txt
sudo ufw status verbose > /tmp/trag-ufw-before.txt
```

Если swap отсутствует, создайте 2 ГБ только по согласованной серверной процедуре:

```bash
swapon --show
```

Не изменяйте существующий swap без проверки владельца VPS.

## 3. Пользователь, каталоги и код

```bash
sudo useradd --system --home /opt/trag-assistant --shell /usr/sbin/nologin trag
sudo mkdir -p /opt/trag-assistant /etc/trag-assistant /var/lib/trag-assistant
sudo git clone https://github.com/PAUL-V-STEP/TRAG-ASSISTANT.git /opt/trag-assistant
sudo python3.11 -m venv /opt/trag-assistant/.venv
sudo /opt/trag-assistant/.venv/bin/python -m pip install -r /opt/trag-assistant/requirements.lock
sudo chown -R trag:trag /opt/trag-assistant /var/lib/trag-assistant
```

Production venv содержит только `requirements.lock`. Проверьте отсутствие запрещённых пакетов:

```bash
sudo -u trag /opt/trag-assistant/.venv/bin/python -m pip check
! grep -Ei '^(torch|sentence-transformers)(==|\[)' /opt/trag-assistant/requirements.lock
```

## 4. Конфигурация вне кода

Создайте `/etc/trag-assistant/trag.env` без реальных значений в репозитории:

```dotenv
APP_MODE=telegram
APP_PROFILE=production
TRAG_DATA_DIR=/var/lib/trag-assistant
PROXYAPI_API_KEY=заполнить_локально
PROXYAPI_BASE_URL=https://api.proxyapi.ru/v1
PROXYAPI_BALANCE_URL=https://api.proxyapi.ru/proxyapi/balance
LLM_PROVIDER=proxyapi
LLM_MODEL=openai/gpt-6-luna
NORMALIZER_MODEL=openai/gpt-6-luna
LLM_REASONING_EFFORT=none
EMBEDDING_MODEL=openai/text-embedding-3-small
EMBEDDING_DIMENSIONS=1536

REQUEST_LOG_ENABLED=true
REQUEST_LOG_DB=logs/requests.db
INDEX_REGISTRY_DB=data/index_registry.sqlite
CHROMA_DIR=data/chroma_db
CACHE_DIR=cache
CACHE_INDEX_PREFIX=cache__
APP_LOG_FILE=logs/app.log
PIPELINE_LOG_FILE=logs/pipeline.jsonl
TRACE_FILE=logs/trace/trace.jsonl
TRACE_OUTPUT=file

BUDGET_DAILY_RUB=100
BUDGET_MONTHLY_RUB=1000
PRICE_SAFETY_FACTOR=1.2
DISPLAY_TZ=Europe/Moscow
ADMIN_SUMMARY_ENABLED=true
ADMIN_SUMMARY_TIME=09:00

QA_LAYER_ENABLED=true
QA_MODE=full
QA_REQUIRE_VERIFIED=true
QA_VALIDATE_STRICT=true
QA_TOOL_IGNORE_VERIFIED=false
QA_HYBRID_DRAFT_MODE=exclude
CHUNKER_VERSION=2
RETRIEVER_VERSION=2
ASSEMBLY_VERSION=1
REF_NOTICE_VERSION=1
REFS_REQUIRE_MAPPED=true
REF_EXPAND_ENABLED=false

TG_BOT_TOKEN=заполнить_локально
TG_ADMIN_IDS=заполнить_числовой_id
TG_ALLOWED_IDS=
TG_MAX_CONCURRENCY=1
TG_USER_DAILY_LIMIT=10
TG_USER_RATE_PER_MIN=5
TG_SESSION_TTL_S=3600
TG_SHOW_SOURCE=true

BALANCE_CHECK_INTERVAL_S=900
BALANCE_LOW_RUB=200
BALANCE_CRITICAL_RUB=50
BALANCE_HYSTERESIS_RUB=20
BALANCE_ALERT_REPEAT_S=21600
DISK_CHECK_INTERVAL_S=900
DISK_WARN_SHARE=0.8
DISK_CRITICAL_SHARE=0.9
```

`OPENAI_API_KEY` в этот файл не добавляется. Настройте владельца и права:

```bash
sudo chown trag:trag /etc/trag-assistant/trag.env
sudo chmod 600 /etc/trag-assistant/trag.env
```

Все рабочие данные находятся вне каталога кода. Не переносите `.env`, базы, кеш или Chroma в `/opt/trag-assistant`.

## 5. Linux-модульные тесты без dev-зависимостей в production

Используйте временный test venv вне production-каталогов. Реальный RAGAS и платные smoke-тесты на VPS не запускаются.

```bash
sudo python3.11 -m venv /tmp/trag-test-venv
sudo /tmp/trag-test-venv/bin/python -m pip install -r /opt/trag-assistant/requirements-dev.lock
cd /opt/trag-assistant
sudo -u trag /tmp/trag-test-venv/bin/python -m pytest tests -q
sudo rm -rf /tmp/trag-test-venv
```

Все тесты текущей версии, включая `GateTests.test_list_to_types_standalone` и тесты 65–174, должны завершиться успешно. Не устанавливайте test venv в `/opt/trag-assistant` и не оставляйте его после прогона.

## 6. Построение индекса

Служба ещё не запущена. Команда выполняет платные embeddings через ProxyAPI:

```bash
cd /opt/trag-assistant
sudo -u trag /opt/trag-assistant/.venv/bin/python -m assistant_api.app --rebuild-index
```

Обычный запуск не пересобирает индекс автоматически. При обновлении кода `--rebuild-index` не выполняется. Если версия отсутствует или остаётся `building`, службу не запускайте.

## 7. Проверка памяти

С production-зависимостями и готовым индексом:

```bash
sudo -u trag /opt/trag-assistant/.venv/bin/python /opt/trag-assistant/scripts/memory_check.py
```

Скрипт инициализирует приложение, загружает готовый индекс и обрабатывает серию запросов. При `TRAG-*` или превышении 800 MiB развёртывание останавливается. Повышение памяти VPS или `MemoryMax` требует согласования владельца.

## 8. systemd

```bash
sudo cp /opt/trag-assistant/deploy/trag-bot.service /etc/systemd/system/trag-bot.service
sudo systemctl daemon-reload
sudo systemctl enable trag-bot
sudo systemctl start trag-bot
sudo systemctl status trag-bot --no-pager
```

Проверки:

- `Restart=on-failure`, `MemoryMax=800M`, пользователь `trag`;
- long polling, новых listening ports нет;
- `python -m assistant_api.app` или console на общих данных при работающей службе завершается кодом 75;
- журнал пишется в `/var/lib/trag-assistant`, а не в каталог кода;
- после перезагрузки VPS служба запускается автоматически.

Проверка блокировки:

```bash
cd /opt/trag-assistant
sudo -u trag /opt/trag-assistant/.venv/bin/python -m assistant_api.app
echo $?  # ожидается 75 при работающем trag-bot
```

## 9. Независимость существующих сервисов

До и после установки:

```bash
sudo /opt/trag-assistant/deploy/check_install.sh
diff -u /tmp/trag-systemd-before.txt <(systemctl list-unit-files --type=service)
diff -u /tmp/trag-ports-before.txt <(ss -ltnp)
diff -u /tmp/trag-ufw-before.txt <(sudo ufw status verbose)
```

В списке юнитов появится только TRAG и при необходимости backup timer. Существующие юниты hwstud.ru/ai-and-hi.ru, Caddy и ufw не редактируются. Оба сайта должны оставаться доступными.

## 10. Обновление

```bash
sudo systemctl stop trag-bot
cd /opt/trag-assistant
sudo -u trag git pull
sudo -u trag /opt/trag-assistant/.venv/bin/python -m pip install -r requirements.lock
sudo -u trag /opt/trag-assistant/.venv/bin/python -m pip check
sudo systemctl start trag-bot
```

Обновление не удаляет и не перемещает журнал, Chroma, реестр, кеш и `.env`. Автоматическая пересборка индекса при `git pull` запрещена. При смене компонентов `index_version` выполните отдельную согласованную пересборку при остановленной службе.

После `git pull` сверьте SHA-256 `qa_base.yaml` и `missing_docs.yaml` с фактическими путями и хешами в `app.log`. Версионируемые входные файлы остаются в `/opt/trag-assistant` и не копируются в `/var/lib/trag-assistant`. Если изменился `missing_docs.yaml`, остановите службу и явно пересоберите текущий индекс: обычного `git pull` для обновления `external_refs.doc_id` недостаточно.

## 11. Ежедневный backup

Установка timer:

```bash
sudo cp /opt/trag-assistant/deploy/trag-backup.service /etc/systemd/system/
sudo cp /opt/trag-assistant/deploy/trag-backup.timer /etc/systemd/system/
sudo chmod 755 /opt/trag-assistant/deploy/run-backup.sh
sudo systemctl daemon-reload
sudo systemctl enable --now trag-backup.timer
sudo systemctl list-timers trag-backup.timer
```

`run-backup.sh` останавливает службу только если она работала, получает `ProcessLock` через `scripts/backup.py` и возвращает службу в исходное состояние. SQLite копируется через online backup; Chroma — при остановленной записи.

Копия собирается во временном каталоге и публикуется только после проверки SHA-256 всех файлов из `manifest.json`. Для текущего `pipeline.jsonl` фиксируются identity и отсечка до снимка SQLite; при ротации процедура повторяется не более трёх раз. Ротированные gzip-части копируются инкрементально. Повреждённые JSONL-строки сохраняются и группируются по `damage_key` без публикации их текста в уведомлениях. Trace копируется только для запросов не в состоянии `in_progress`. Несогласованность JSONL и `requests`, нехватка места или ошибка хеша не даёт опубликованной копии и создаёт incident.

Перед копией проверяются критический диск и свободное место. При нехватке копия не создается, администратор уведомляется. Хранятся 7 daily-копий и monthly-копии на 1-е число бессрочно.

Ручной запуск:

```bash
sudo systemctl start trag-backup.service
```

Старые месячные копии администратор периодически переносит с VPS вручную. Внешнее хранилище в версии 1.4.8 не автоматизируется.

## 12. Проверка восстановления

Сначала проверьте backup без изменения данных:

```bash
sudo -u trag /opt/trag-assistant/.venv/bin/python /opt/trag-assistant/scripts/restore_backup.py \
  --backup /var/lib/trag-assistant/backups/daily-YYYY-MM-DD-HHMMSS \
  --verify-only
```

Затем восстановите в **пустой** проверочный каталог:

```bash
sudo mkdir -p /var/lib/trag-assistant-restore-check
sudo chown trag:trag /var/lib/trag-assistant-restore-check
sudo -u trag /opt/trag-assistant/.venv/bin/python /opt/trag-assistant/scripts/restore_backup.py \
  --backup /var/lib/trag-assistant/backups/daily-YYYY-MM-DD-HHMMSS \
  --target /var/lib/trag-assistant-restore-check
```

Скрипт выполняет `PRAGMA integrity_check` до и после копии и отказывается перезаписывать непустой каталог. Для проверки используйте отдельный `TRAG_DATA_DIR`; не запускайте production-конвейер на проверочной копии одновременно с основным.

Production-восстановление выполняется при остановленной службе. Существующие данные сначала перемещаются в резервный каталог вручную; скрипт намеренно не перезаписывает их автоматически.

## 13. Риски и эксплуатационные ограничения

- RPO — не более 24 ч, RTO — не более 2 ч.
- Копии находятся только на том же VPS и не защищают от потери VPS.
- При устаревших тарифах возможен перерасход последнего вызова; он учитывается и вызывает уведомление.
- Пять вопросов RAGAS — малая выборка; совпадающий судья/рабочая модель не даёт независимой оценки.
- Месячный лимит может быть исчерпан примерно за 10 активных дней — это принятое поведение.
