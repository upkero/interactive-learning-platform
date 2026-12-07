# Как устроен интерфейс

[Оглавление](README.md) · [Карта экранов](ux/screens.md)

Next.js App Router описывает маршруты в `frontend/src/app/[locale]/`. Группа `(auth)` содержит вход и регистрацию. В `(main)` общий layout собирает шапку и проверку сессии. Папки `features` содержат сценарии, `entities` — модели и запросы для сущностей, `shared` — HTTP-клиент, локализацию и общие UI-компоненты. [Маршруты](../frontend/src/app/%5Blocale%5D/) · [Правила слоёв](../AGENTS.md)

## От экрана к коду

| Экран             | Маршрут после префикса языка | Где искать поведение                                                                            |
| ----------------- | ---------------------------- | ----------------------------------------------------------------------------------------------- |
| Э1. Мои материалы | `/materials`                 | [Список, фильтр и карточка квоты](../frontend/src/features/materials/).                         |
| Э2. Загрузка      | `/upload`                    | [Выбор файла, вставка ссылки и ожидание разбора](../frontend/src/features/upload/).             |
| Э3. Выбор тем     | `/documents/[id]/topics`     | [Дерево и расчёт плана](../frontend/src/features/topics/).                                      |
| Э4. Параметры     | `/documents/[id]/questions`  | [Профиль генерации и запуск](../frontend/src/features/questions/).                              |
| Э5. Прогресс      | `/documents/[id]/progress`   | [Журнал, карточки частей и итог запуска](../frontend/src/features/progress/).                   |
| Э6. Конспект      | `/parts/[id]`                | [Markdown, математические формулы, изображения и виджеты](../frontend/src/features/part-view/). |
| Э7. Квиз          | `/parts/[id]/quiz`           | [Ввод ответа и обратная связь](../frontend/src/features/quiz/).                                 |
| Э8. Доступ        | Диалог на Э1 или Э6          | [Форма email и обработка ошибок](../frontend/src/features/share/).                              |

## Сессия и данные

FastAPI выдаёт сессионную HTTP-only cookie при регистрации и входе. `SessionGate` проверяет сессию, а общий HTTP-клиент использует типы OpenAPI. Серверные ошибки переводятся по `error_code` в словарях `ru` и `en`. Данные запросов и правила их инвалидации находятся рядом с сущностью или сценарием в TanStack Query. [Роутеры авторизации](../backend/src/app/api/v1/routers/auth.py) · [SessionGate](../frontend/src/features/auth/ui/SessionGate.tsx) · [HTTP-слой](../frontend/src/shared/api/) · [Словари](../frontend/src/shared/i18n/messages/)

Выбор тем закодирован в параметре `topics` URL. Э3 с небольшой задержкой запрашивает расчёт и открывает Э4 после получения плана для текущего набора. Общий guard проверяет статус документа на шагах мастера. Если квота изменилась и запуск вернул `402 quota_exceeded`, форма возвращает пользователя к выбору с сохранёнными темами. [Выбор тем](../frontend/src/features/topics/ui/TopicsFeature.tsx) · [Параметры запуска](../frontend/src/features/questions/ui/QuestionsFeature.tsx) · [Guard документа](../frontend/src/entities/document/guard/)

На Э5 прогресс читается одновременно через SSE и GET документа. Поток обновляет журнал, а сохранённое состояние помогает показать итог при разрыве соединения. При локальном запуске Next.js проксирует SSE отдельным обработчиком, который передаёт cookie и курсор и закрывает поток при отключении upstream. В production этот маршрут проксирует Nginx. [Клиент SSE](../frontend/src/entities/document/model/events.ts) · [Прокси Next.js](../frontend/src/app/api/v1/documents/%5Bid%5D/events/route.ts) · [Маршрут Nginx](../infra/nginx/grasp.conf)

## Как отображается конспект

`PartView` получает опубликованную часть. `PartMarkdown` рендерит Markdown и связывает директивы с данными части по `ref`. Оглавление использует ID заголовков, которые присылает бэкенд. KaTeX отображает формулы, подсветка применяется к блокам кода. `::image` получает URL изображения, `::widget` открывает компонент или iframe, `::quiz` показывает задание. При отложенных виджетах страница обновляет данные части, сохраняя загруженный текст на экране. [PartView](../frontend/src/features/part-view/ui/PartView.tsx) · [PartMarkdown](../frontend/src/features/part-view/ui/PartMarkdown.tsx) · [Виджеты и песочница](widgets.md)
