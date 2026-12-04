# AGENTS.md — правила фронтенда Grasp

Этот файл обязателен для всех агентов и разработчиков, работающих с `frontend/`.
Правила ниже — часть контракта проекта (GRASP / Feature-Sliced Design).

## 1. Архитектура: Feature-Sliced Design

Исходный код фронтенда организован строго по слоям:

```
frontend/src/
  app/       # Next.js App Router: маршруты, layouts, providers
  widgets/   # композиция фич и сущностей (шапка, каркас экрана и т.п.)
  features/  # пользовательские сценарии (auth, locale, materials, ...)
  entities/  # доменные сущности и их API-хуки (user, document, ...)
  shared/    # переиспользуемое: api, i18n, ui, lib, styles
```

Правила импортов:

- Зависимости идут только сверху вниз: `app → widgets → features → entities → shared`.
- Импорт между слайсами — **только через public API**: `index.ts` в корне слайса.
  Например: `import { UserMenu } from '@/features/auth'`, а не
  `@/features/auth/ui/UserMenu`.
- Внутри одного слайса можно импортировать его внутренние модули напрямую.
- Фичи **не импортируют другие фичи**. Композиция нескольких фич допускается
  только в `widgets/` или `app/`.
- `shared` не импортирует `entities`, `features`, `widgets`, `app`.
- Не создавайте циклические зависимости между слайсами.

Обязательные public API:

- `frontend/src/entities/<entity>/index.ts`
- `frontend/src/features/<feature>/index.ts`
- `frontend/src/widgets/<widget>/index.ts`
- `frontend/src/shared/ui/index.ts` — для общих UI-компонентов.

## 2. Стили: CSS Modules + токены

- Разрешены **только CSS Modules**: файлы `*.module.css` рядом с компонентом.
- Цвета, отступы, радиусы, типографика, анимации — только через токены
  `--g-*` из `frontend/src/shared/styles/tokens.css`.
- `frontend/src/shared/styles/tokens.css` и
  `frontend/src/shared/styles/globals.css` подключаются один раз —
  в `frontend/src/app/[locale]/layout.tsx`.
- **Tailwind CSS запрещён и не установлен.** Не добавляйте Tailwind-классы,
  `@tailwind`-директивы, `tailwind.config.*`, `postcss`-плагины Tailwind.
- Глобальные стили допустимы только в `globals.css` (reset и базовые стили
  `html`/`body`). Стили компонентов — только в CSS Modules.
- Не хардкодьте цвета. Для интерактивных элементов обязателен видимый
  `:focus-visible`. Учитывайте `prefers-reduced-motion` (токены длительностей
  уже обнуляются в `tokens.css`).
- Имена классов в CSS Modules — `camelCase`.

## 3. Next.js 15 App Router + next-intl

- Все страницы и layouts лежат в `frontend/src/app/[locale]/`.
- В Next.js 15 `params` — это **Promise**. Его обязательно нужно `await`:
  ```tsx
  export default async function Page({
    params,
  }: {
    params: Promise<{ locale: string; id: string }>;
  }) {
    const { locale, id } = await params;
    // ...
  }
  ```
- Локали: `ru` (по умолчанию) и `en`, `localePrefix: 'always'`.
  Конфигурация — `frontend/src/shared/i18n/` (`config.ts`, `routing.ts`,
  `request.ts`), middleware — `frontend/src/middleware.ts`.
- Серверные компоненты — по умолчанию. `'use client'` — только на листовых
  интерактивных компонентах.
- Тексты — только через `useTranslations` (клиент) или `getTranslations`
  (сервер). Русских литералов в JSX быть не должно.
- Ошибки API показываются только по коду: `errors.<error_code>`.
- Группы маршрутов:
  - `app/[locale]/(main)/` — приватная зона с `SessionGate`, шапкой
    (`UserMenu`, `QuotaBadge`, `LocaleSwitch`) и общим layout;
  - `app/[locale]/(auth)/` — вход и регистрация без `SessionGate`.

Маршруты экранов:

| Экран | Маршрут |
| --- | --- |
| Э1. Мои материалы | `/[locale]/materials` |
| Э2. Загрузка | `/[locale]/upload` |
| Э3. Выбор тем | `/[locale]/documents/[id]/topics` |
| Э4. Параметры генерации | `/[locale]/documents/[id]/questions` |
| Э5. Прогресс | `/[locale]/documents/[id]/progress` |
| Э6. Материал | `/[locale]/parts/[id]` |
| Э7. Квиз | `/[locale]/parts/[id]/quiz` |
| Вход / регистрация | `/[locale]/login`, `/[locale]/register` |

## 4. Данные и API

- Типы API — только из `frontend/src/shared/api/schema.d.ts`
  (генерируется, руками не править).
- HTTP-запросы — только в `shared/api` и в хуках сущностей/фич.
  Компоненты не вызывают `apiClient` напрямую.
- Ключи кэша TanStack Query — только из объявленных констант
  (`ME_QUERY_KEY`, `QUOTA_QUERY_KEY` и т.п.). После мутаций инвалидируйте
  конкретные ключи.
- У каждого запроса три состояния: скелетон/загрузка, пусто (с действием),
  ошибка (текст + «Повторить»).
- Квота отображается по `GET /me/quota` (`components['schemas']['QuotaOut']`:
  `available`, `monthly_limit`, `period_end`).
- `rehype-raw` и `dangerouslySetInnerHTML` запрещены.

## 5. Проверки перед сдачей

Из корня проекта:

```bash
pnpm --dir frontend typecheck
pnpm --dir frontend build
pnpm --dir frontend lint
pnpm --dir frontend test
```

Минимально допустимый результат: `typecheck` и `build` проходят без ошибок.
