# Тесты и CI

[Оглавление](README.md)

## Бэкенд

В CI используется Python 3.12. Выполняйте команды из `backend/`. Для тестов задайте переменные с адресами тестовых сервисов и тестовый `AUTH_JWT_SECRET` длиной от 32 символов. Интеграционным тестам нужны PostgreSQL 17 с pgvector, Redis, S3 и Mailpit. Тесты интеграции с MinIO используют AIStor и лицензию, а миграционные проверки выполняются на отдельной БД.

```sh
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests evals
uv run pytest -m unit
uv run pytest -m 'unit or integration'
```

Проверить соответствие схемы ORM уже применённым миграциям можно командой `uv run alembic check`. Команды CI, включая полный цикл миграций на временной базе, находятся в [workflow](../.github/workflows/ci.yml).

## Фронтенд и пакеты

Из корня репозитория запустите проверки с Node.js 22 и pnpm 9.

```sh
pnpm install --frozen-lockfile
pnpm -r lint
pnpm -r typecheck
pnpm -r test
pnpm -r build
```

За браузерное покрытие примитивов отвечает Storybook. Для одной сборки используйте `pnpm --filter @grasp/primitives build-storybook`. Настройки lint, правил импортов и локализации описаны в [правилах фронтенда](../AGENTS.md).

## Сквозные проверки

Запустите [демостек](../README.ru.md#попробовать-демо), затем из корня выполните Playwright. Если Chromium установлен отдельно, можно задать путь через `CHROMIUM_EXECUTABLE_PATH`. Для запуска с другим адресом задайте `PLAYWRIGHT_BASE_URL`.

```sh
pnpm --filter grasp-frontend... install --frozen-lockfile
pnpm --dir frontend exec playwright install chromium
pnpm --dir frontend test:e2e
```

| Проверка CI           | Что покрывает                                                                                                                                                                                                                         |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `e2e`                 | Регистрацию, загрузку Markdown, выбор темы, прогресс SSE, просмотр конспекта, конфиг-виджет, квиз и шаринг. Chromium проверяет desktop, mobile и dark. Для узкого экрана запускается axe. Детерминированная LLM отвечает по фикстуре. |
| `sandbox-integration` | Реальный `/run`, очередь, дедлайн и восстановление, рендер и получение PNG клиентом бэкенда.                                                                                                                                          |
| `widget-isolation`    | Материал из тестовой БД через FastAPI, Nginx и TLS, iframe, таймаут Worker и согласованность сборок хоста.                                                                                                                            |
| `storybook`           | Визуальные проверки примитивов, читаемость, доступность и отдельные проверки производительности.                                                                                                                                      |

При локальном сбое Playwright сохраняет артефакты в `frontend/test-results/` и отчёт в `frontend/playwright-report/`. В GitHub Actions отчёты доступны в артефактах соответствующего запуска. Проверка нового кодового виджета с живой моделью на целевом HTTPS описана в [руководстве по выкладке](operations.md#первая-выкладка-json-виджетов).

## Обновление контрактов

После изменения API пересоберите OpenAPI и типы клиента из корня. CI сравнивает сгенерированные файлы с теми, что входят в коммит.

```sh
make gen-api
pnpm --dir frontend api:gen
git diff -- backend/openapi.json frontend/src/shared/api/schema.d.ts
```

После изменения примитива пересоберите и сравните каталог:

```sh
pnpm --filter @grasp/primitives catalog
cp primitives/dist/catalog.json backend/resources/catalog.json
git diff -- primitives/dist/catalog.json backend/resources/catalog.json
```

Формат каталога и потребители описаны в [ADR-0010](adr/0010-primitive-contract.md).
