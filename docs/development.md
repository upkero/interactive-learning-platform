# Разработка и настройки

[Оглавление](README.md)

Для знакомства с интерфейсом запустите [демо](../README.ru.md#попробовать-демо). Ниже описан полноценный стек для загрузки своих материалов и работы с выбранными моделями. Команды рассчитаны на Bash и выполняются из корня репозитория.

## Подготовить окружение

1. Установите Docker с Compose v2. Для запуска инструментов разработки на хосте понадобятся Python 3.12 и uv, Node.js 22 и pnpm 9, как в CI.
2. Создайте `backend/.env` из шаблона, если его ещё нет. Для локального стека настройте пароль Grafana и проверьте адреса сервисов. [Шаблон переменных](../backend/.env.example) · [Правила хранения секретов](adr/0008-config-and-secrets.md)
3. Подготовьте XFS-каталог для `MINIO_DATA_DIR` и файл лицензии `infra/license/minio.license`. Войдите в GHCR с учётной записью, у которой есть право читать приватный пакет `aistor-minio`. [Подготовка диска](minio-xfs.md)

```sh
test -f backend/.env || cp backend/.env.example backend/.env
docker login ghcr.io
```

При каждом вызове основного Compose используйте `--env-file backend/.env`. Compose читает его для подстановки переменных в YAML, а сервисы получают окружение из `env_file` и `environment` в своих секциях.

## Запустить полный стек

```sh
docker compose --env-file backend/.env -f infra/compose.yml config --quiet
docker compose --env-file backend/.env -f infra/compose.yml up -d --build
docker compose --env-file backend/.env -f infra/compose.yml ps -a
curl --fail http://localhost:8000/health/ready
```

На старте Compose создаёт бакеты, применяет миграции и загружает каталог примитивов. Успешные одноразовые сервисы `minio-init`, `migrate` и `primitive-catalog` завершаются с кодом 0. Повторный запуск оставляет данные в томах Compose и в XFS-каталоге.

| Сервис      | Адрес с компьютера разработчика                             |
| ----------- | ----------------------------------------------------------- |
| Приложение  | [localhost:3000](http://localhost:3000)                     |
| Swagger     | [localhost:8000/docs](http://localhost:8000/docs)           |
| Widget host | [localhost:8081/host.html](http://localhost:8081/host.html) |
| Mailpit     | [localhost:8025](http://localhost:8025)                     |
| Grafana     | [localhost:3001](http://localhost:3001)                     |
| Prometheus  | [localhost:9090](http://localhost:9090)                     |

В изолированной базе для разработки можно добавить готовые учебные материалы. Пароль для `alice@example.com` и `bob@example.com` задаёт `SEED_PASSWORD`. Записи используют детерминированные тестовые эмбеддинги.

```sh
docker compose --env-file backend/.env -f infra/compose.yml --profile seed run --rm seed
```

## Выбрать режим генерации

| Настройка                   | Назначение                                                                                                                                                              |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SOLVER_PIPELINE=stub`      | Воркер публикует заготовку. Режим удобен для быстрой проверки мастера. Для разбора источников всё равно могут понадобиться вызовы модели, например для определения тем. |
| `SOLVER_PIPELINE=real`      | Решатель составляет конспект по содержимому выбранных тем, подбирает виджеты и формирует задания.                                                                       |
| `SOLVER_SYNTH_ENABLED=true` | Разрешает синтез нового виджета через песочницу. Включайте после настройки модели для описания PNG и проверки [пути показа виджета](widgets.md).                        |
| `LLM_*`                     | Основной профиль вызовов модели. Провайдеры в коде — Anthropic, OpenAI-совместимый API и Ollama.                                                                        |
| `LLM_CHEAP_*`               | Профиль проверок, поиска и разбора. Смена провайдера требует собственного ключа и URL, если их требует провайдер.                                                       |
| `LLM_CODE_DESCRIBE_*`       | Необязательный отдельный профиль описания сгенерированных виджетов. Требует PNG на входе и структурированный ответ. Без него применяется дешёвый профиль.               |
| `EMBEDDINGS_*`              | BGE-M3 локально или Voyage через API. При смене модели или ревизии обновите эмбеддинги библиотеки и проверьте порог поиска.                                             |

Чтобы запустить Ollama, оставьте её настройки в `backend/.env` и загрузите модель из шаблона. `llama3.2` в этой конфигурации принимает текст. Для описания изображений используйте совместимую модель.

```sh
docker compose --env-file backend/.env -f infra/compose.yml --profile local-llm up -d
docker compose --env-file backend/.env -f infra/compose.yml --profile local-llm exec ollama ollama pull llama3.2
```

После изменения окружения повторите `up -d` с теми же файлами и профилями, чтобы Compose пересоздал затронутые контейнеры. Для локальных команд из `backend/` замените адреса сервисов на адреса, доступные с хоста. В основном Compose Redis и песочница доступны внутри контейнерной сети. Параметры контейнерных портов задаёт [Compose](../infra/compose.yml).

## Запустить фронтенд с хоста

Оставьте API и воркер в Compose, а Next.js запустите в режиме разработки. Для этого остановите контейнер `frontend`, если он занял порт 3000. Next.js по умолчанию направляет запросы API на `http://localhost:8000`. Для другого адреса настройте `API_INTERNAL_URL` в `frontend/.env.local`.

```sh
docker compose --env-file backend/.env -f infra/compose.yml stop frontend
pnpm --filter grasp-frontend... install --frozen-lockfile
pnpm --dir frontend dev
```

## Адреса и файлы

- `backend/.env` задаёт окружение API и фоновых задач. `frontend/.env.example` описывает адреса для запуска Next.js с хоста.
- `API_INTERNAL_URL` — адрес FastAPI для серверных запросов Next.js. `PUBLIC_APP_URL` — внешний адрес приложения, в том числе для ссылок в письмах.
- `S3_ENDPOINT_URL` используется бэкендом внутри сети. `S3_PUBLIC_ENDPOINT_URL` должен быть доступен браузеру и используется при подписании ссылок на изображения.
- Размер PDF и DOCX ограничен 50 МиБ, Markdown — 5 МиБ. Актуальные лимиты страниц и распакованных файлов берутся из `UPLOAD_*`. [Шаблон переменных](../backend/.env.example)

[Тесты и генерация контрактов](testing.md) · [Диагностика локального стека](operations.md#диагностика)
