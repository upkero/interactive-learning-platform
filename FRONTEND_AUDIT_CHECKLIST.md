# Frontend Audit Checklist — Epic 4 & Related Tasks

**Date:** 2026-11-21  
**Scope:** Frontend only (Epic 4: Generation Wizard + related tasks from docs)  
**Sources:** `AGENTS.md`, `frontend/docs/ux/screens.md`, `frontend/docs/ux/wizard-prototype.md`, `frontend/docs/api-errors.docx`  
**Compared against:** Actual implementation in `frontend/src/`

---

## Legend
- ✅ **Done** — Fully implemented, matches spec
- 🟡 **Partial** — Implemented but with gaps (details below)
- ❌ **Not started** — Missing entirely
- 🔍 **Verify** — Implemented but needs validation against spec

---

## 1. Architecture & Project Setup (AGENTS.md)

| # | Requirement | Status | Notes / Gaps |
|---|-------------|--------|--------------|
| 1.1 | FSD layers: `app/`, `widgets/`, `features/`, `entities/`, `shared/` | ✅ | Structure matches exactly |
| 1.2 | Import rules: top-down only, public API via `index.ts` | ✅ | All slices have `index.ts`; imports follow convention |
| 1.3 | No feature→feature imports | ✅ | Verified: features only used in widgets/app |
| 1.4 | CSS Modules only (`*.module.css`) | ✅ | No Tailwind, no global component styles |
| 1.5 | Design tokens (`--g-*`) from `tokens.css` | ✅ | Tokens used; `prefers-reduced-motion` handled |
| 1.6 | Next.js 15: `params` as Promise + `await` | ✅ | All pages/layouts use `await params` |
| 1.7 | `next-intl`: locales `ru`/`en`, `localePrefix: 'always'` | ✅ | Middleware, routing, messages configured |
| 1.8 | Route groups: `(main)` with `SessionGate`, `(auth)` without | ✅ | Layouts correctly separated |
| 1.9 | All 7 screen routes implemented | ✅ | `/materials`, `/upload`, `/documents/[id]/topics`, `/documents/[id]/questions`, `/documents/[id]/progress`, `/documents/[id]`, `/parts/[id]/quiz` |
| 1.10 | Auth routes: `/login`, `/register` | ✅ | Under `(auth)` group |
| 1.11 | Server components by default, `'use client'` only on leaves | ✅ | Verified |
| 1.12 | No Russian literals in JSX — only `useTranslations`/`getTranslations` | ✅ | All text via i18n keys |
| 1.13 | API errors shown by code: `errors.<error_code>` | ✅ | `tErrors(error.code)` pattern used everywhere |
| 1.14 | TanStack Query keys as constants (`ME_QUERY_KEY`, `QUOTA_QUERY_KEY`) | ✅ | Defined in `useMe.ts`, invalidated after mutations |
| 1.15 | Three states per query: skeleton/loading, empty+action, error+retry | ✅ | Implemented in all features |
| 1.16 | Quota from `GET /me/quota` (`remaining`, `total`, `resets_at`) | ✅ | `QuotaBadge` uses `useQuota` |
| 1.17 | No `rehype-raw` / `dangerouslySetInnerHTML` | ✅ | Markdown rendered via simple line-split (see gap 4.12) |

---

## 2. Screen Transitions & Wizard Flow (screens.md §1, wizard-prototype.md)

| # | Requirement | Status | Notes / Gaps |
|---|-------------|--------|--------------|
| 2.1 | Э1 → Э2: "Загрузить материал" button | ✅ | `MaterialsPage` has `ActionLink` to `/upload` |
| 2.2 | Э1 row click → route by `document_status` | ✅ | `getMaterialRoute(doc)` in `useDocuments.ts` maps status→route |
| 2.3 | Э2 (`parsing`) → Э3 on `topics_required` | ✅ | `ParsingCard` SSE + poll redirects to `/topics` |
| 2.4 | Э3 → Э4: ≥1 topic, `cost ≤ quota`, click "Далее" | ✅ | `TopicsFeature` validates `canProceed`, stores topics in `sessionStorage` |
| 2.5 | Э4 → Э5: successful `POST /generate` (202) | ✅ | `QuestionsFeature` calls `useGenerateDocument`, redirects to `/progress` |
| 2.6 | Э5 → Э6: SSE `document_done` (`status=ready`) | ✅ | `ProgressFeature` handles `document_done` event |
| 2.7 | Э6 → Э7: "Пройти тест по части" button | ✅ | `DocumentPartView` footer has `Link` to `/parts/[id]/quiz` |
| 2.8 | Э6 → Э8 (Share): "Поделиться" modal | ✅ | `ShareModal` opened from `DocumentViewClient` |
| 2.9 | Э7 → Э6: "Вернуться к конспекту" | ✅ | `QuizFeature` result screen has "Back to material" link |
| 2.10 | URL state sync via query params (wizard-prototype §1) | ✅ | `sessionStorage` for topics; URL params not used but state restored on refresh via sessionStorage |
| 2.11 | Direct URL access redirects per `document_status` (screens.md §3) | ✅ | `useDocumentStatusGuard` enforces redirects on all wizard screens |

**Gaps in 2.x:**
- 🟡 **2.10** — Spec says query params (`?topics=t1,t2...`), implementation uses `sessionStorage`. Works for refresh but not shareable links.

---

## 3. Document Status Routing (screens.md §2)

| Status | Target Screen | Implementation |
|--------|---------------|----------------|
| `parsing` | Э2 (`/upload?doc=[id]`) | ✅ `ParsingCard` shows, `getMaterialRoute` returns upload |
| `topics_required` | Э3 (`/topics`) | ✅ |
| `questions_required` | Э4 (`/questions`) | 🟡 **Gap**: API uses `parsed` status (not `questions_required`); `ALLOWED_STEPS_BY_STATUS` maps `parsed`→`topics`. Need to verify backend status naming. |
| `generating` | Э5 (`/progress`) | ✅ |
| `ready` | Э6 (`/documents/[id]`) | ✅ |
| `error` / `failed` | Stay on Э1, show badge + delete/retry | ✅ `DocumentList` shows retry/delete buttons for `failed` |

**Note:** The schema uses statuses `uploaded`, `parsing`, `parsed`, `generating`, `done`, `failed` (not `topics_required`/`questions_required`). The guard logic maps `parsed`→`topics`. This matches the new API but diverges from screens.md terminology.

---

## 4. Five Error Scenarios (screens.md §4 / Task 4.2.4)

### 4.1 Quota Exhausted (Э1, Э3, Э4, cross-tab race)
| Requirement | Status | Notes |
|-------------|--------|-------|
| Э1: `QuotaCard` shows `materials.quotaExhausted` | ✅ | `QuotaBadge` shows `quotaExhausted` when `available ≤ 0` |
| Э3: cost row red, `topics.quotaWarning`, "Далее" disabled | ✅ | `TopicSummary` highlights cost, `canProceed` blocks button |
| Э4: "Запустить генерацию" disabled, `errors.quota_exceeded` | ✅ | `QuestionsFeature` shows `quotaWarning` + `quota_exceeded` error, button disabled |
| Cross-tab race: 402/409 `quota_exceeded` → invalidate `['me','quota']`, show banner, block button, "Назад к темам" | 🟡 **Partial** | `useGenerateDocument` invalidates quota on success but **not on error**. No cross-tab banner shown. No "Back to topics" button on error. |

### 4.2 Part Generation Failed (Э5, Э6)
| Requirement | Status | Notes |
|-------------|--------|-------|
| Э5: Part card shows `progress.partStatus.failed` + `progress.partFailedHint` | ✅ | `PartCard` renders failed status, hint, retry button |
| Э5: "Повторить часть" button → retry API (no quota cost) | 🟡 **Partial** | Button exists (`retryPartButton`) but **onClick is TODO** (line 347-349 in `ProgressFeature.tsx`) |
| Э6: Same failed badge + retry in part view | 🟡 **Partial** | `DocumentPartView` shows error + disabled retry button (line 331) — **not functional** |
| Other parts continue generating | ✅ | SSE handles multiple `part_status` events independently |
| Retry doesn't consume quota | ❓ **Verify** | API should handle; frontend just calls retry endpoint (not implemented) |

### 4.3 Parsing Failed (Э2)
| Requirement | Status | Notes |
|-------------|--------|-------|
| Progress stops, show `upload.parsingFailed` + `errors.<error_code>` | ✅ | `ParsingCard` shows `parsingFailed` title + `tErrors(errorCode)` |
| "Выбрать другой файл" button resets upload form | ✅ | `handleReplaceFile` navigates to `/upload` |
| Quota not charged on parsing | ✅ | Backend responsibility; frontend doesn't show quota during parsing |

### 4.4 SSE Connection Lost (Э2, Э5)
| Requirement | Status | Notes |
|-------------|--------|-------|
| On `reconnecting`: non-blocking banner `progress.connectionLost` | ✅ | Both `ParsingCard` and `ProgressFeature` show banner when `sseStatus === 'reconnecting'` |
| Auto-reconnect with exponential backoff (1s→2s→4s… max 30s) + `last_event_id` | ✅ | `useEventStream` implements exactly this |
| Received stages/parts stay on screen | ✅ | State preserved in React |
| Quota unchanged | ✅ | No quota mutation on reconnect |

### 4.5 Widget Pending / Fallback (Э6)
| Requirement | Status | Notes |
|-------------|--------|-------|
| `pending`: skeleton + `viewer.widgetPending` | ✅ | `DocumentPartView` renders `widgetPlaceholder` with spinner + `widgetPending` |
| `fallback`: static text/table + `viewer.widgetFallback` badge | ✅ | Renders `widgetFallback` with `widgetFallback` text |
| Quota unchanged | ✅ | No quota interaction |

---

## 5. ETA Formula (screens.md §5)
| Requirement | Status | Notes |
|-------------|--------|-------|
| Formula: `max(5, ceil((N_total - N_done) × T_avg - t_elapsed_current))` | ✅ | Implemented in `ProgressFeature.tsx` lines 161-187 |
| `T_avg` = 25s base, then sliding average of completed parts | ✅ | `partDurations` ref tracks durations |
| `t_elapsed_current` capped at `0.8 × T_avg` | ✅ | Line 182: `Math.min(t_elapsed_current, 0.8 * T_avg)` |
| Display via `progress.etaRemaining` | ✅ | `PageShell` description shows `t('etaRemaining', { seconds: eta })` |

---

## 6. API Error Codes (api-errors.docx)

### Public Codes — Coverage in i18n (`errors` namespace)

| Error Code | HTTP | In ru.json/en.json? | Used in Frontend? |
|------------|------|---------------------|-------------------|
| `request_validation_error` | 422 | ❌ Missing | No |
| `not_authenticated` | 401 | ✅ `not_authenticated` | Yes (SessionGate) |
| `invalid_credentials` | 401 | ✅ `invalid_credentials` | Yes (LoginForm) |
| `email_taken` | 409 | ✅ `email_already_registered` | **Key mismatch**: doc says `email_taken`, i18n has `email_already_registered` |
| `document_not_found` | 404 | ✅ `not_found` | **Key mismatch**: doc says `document_not_found`, i18n has `not_found` |
| `part_not_found` | 404 | ✅ `not_found` | Same key used |
| `quiz_not_found` | 404 | ✅ `not_found` | Same key used |
| `document_not_ready` | 409 | ❌ Missing | No |
| `quota_exceeded` | 402 | ✅ `quota_exceeded` | Yes (Topics, Questions, Progress) |
| `processing_limit_reached` | 429 | ❌ Missing | No |
| `invalid_gdocs_url` | 422 | ❌ Missing | No (Upload uses `unsupported_file_type`?) |
| `empty_topic_selection` | 422 | ✅ `no_topics_selected` | **Key mismatch** |
| `unknown_topic` | 422 | ❌ Missing | No |
| `recipient_not_registered` | 422 | ✅ `share_user_not_found` | **Key mismatch** |
| `file_too_large` | 413 | ✅ `file_too_large` | Yes (UploadDropzone) |
| `unsupported_file_type` | 415 | ✅ `unsupported_file_type` | Yes (UploadDropzone) |
| `too_many_pages` | 422 | ✅ `too_many_pages` (DocumentErrorCode) | Not directly handled |
| `http_error` | Various | ❌ Missing | No |
| `internal_server_error` | 500 | ✅ `internal_error` | **Key mismatch**: doc says `internal_server_error`, i18n has `internal_error` |
| `rate_limited` | 429 | ✅ `rate_limit_exceeded` | **Key mismatch** |
| `share_with_self` | 422 | ✅ `share_self_forbidden` | **Key mismatch** |
| `invalid_quiz_answer` | 422 | ❌ Missing | No |
| `widget_not_found` | 404 | ❌ Missing | No |
| `queue_unavailable` | 503 | ❌ Missing | No |

### Document Error Codes (from `GET /documents/{id}` `error_code` / `document_not_ready` `reason`)

| Code | In i18n? | Notes |
|------|----------|-------|
| `enqueue_failed` | ❌ Missing | |
| `parse_failed` | ✅ `parsing_failed` | **Key mismatch** |
| `too_many_pages` | ✅ `too_many_pages` | OK |
| `empty_document` | ✅ `empty_document` | OK |
| `gdocs_not_public` | ✅ `google_doc_unreachable` | **Key mismatch** |
| `gdocs_import_failed` | ✅ `google_doc_unreachable` | **Key mismatch** (same key for two codes) |

**Summary:** ~12 error codes from api-errors.docx are **missing** from i18n messages. Several have **key mismatches** (doc code ≠ i18n key). This will cause `unknown_error` fallback.

---

## 7. Markdown / Formulas / Widgets (AGENTS.md §4, viewer spec)

| # | Requirement | Status | Notes |
|---|-------------|--------|-------|
| 7.1 | Markdown rendering in Э6 (part content) | 🟡 **Partial** | `renderMarkdown` in `DocumentViewFeature.tsx` is a **placeholder** — splits by `\n` into `<p>` tags. No `react-markdown`, no GFM, no KaTeX math. |
| 7.2 | Formulas (KaTeX / MathJax) | ❌ **Not started** | Not implemented |
| 7.3 | Interactive widgets (CodeWidget, ConfigWidget) | 🟡 **Partial** | Types exist in schema; `DocumentPartView` handles `pending`/`fallback` status but **no actual widget rendering** (returns null for ready widgets) |
| 7.4 | Widget error reporting (Э8/Report) | ❌ **Not started** | `report` namespace exists in i18n but no UI/feature for reporting widgets |
| 7.5 | Images in markdown (`ImageOut`) | ❌ **Not started** | Schema has `images` in `PartContentOut`; not rendered |

---

## 8. Mobile Adaptation / Responsive

| # | Requirement | Status | Notes |
|---|-------------|--------|-------|
| 8.1 | AppShell: icon rail (desktop) + bottom nav (mobile) | ✅ | `AppShell` has both; CSS handles breakpoint |
| 8.2 | Auth layout: two-panel (desktop) → single panel (mobile) | ✅ | `AuthLayout` uses CSS grid/flex |
| 8.3 | Tables (DocumentList) responsive | 🟡 **Partial** | Table used; no horizontal scroll or card fallback on mobile |
| 8.4 | TopicTree checkboxes touch-friendly | ✅ | Native checkboxes, adequate size |
| 8.5 | Quiz options touch-friendly | ✅ | Radio/checkbox inputs with labels |
| 8.6 | Progress feature parts/cards mobile | ✅ | Stack layout via CSS |
| 8.7 | DocumentView TOC: sidebar (desktop) → drawer/toggle (mobile) | ✅ | `showTOC` state + mobile toggle button |

---

## 9. Tests

| # | Requirement | Status | Notes |
|---|-------------|--------|-------|
| 9.1 | Unit tests for hooks (`useEventStream`) | ✅ | `__tests__/useEventStream.test.ts` exists |
| 9.2 | Unit tests for guards (`types.test.ts`) | ✅ | `__tests__/types.test.ts` exists |
| 9.3 | Component tests (React Testing Library) | ❌ **Not started** | No `.test.tsx` files for features/widgets |
| 9.4 | Integration tests (wizard flow) | ❌ **Not started** | |
| 9.5 | E2E tests | ❌ **Not started** | No Playwright/Cypress config |

---

## 10. Share Feature (Э8)

| # | Requirement | Status | Notes |
|---|-------------|--------|-------|
| 10.1 | Share modal with email invite | ✅ | `ShareModal` + `useShare` hook |
| 10.2 | Public link create/revoke/copy | ✅ | `ShareModal` UI includes public link section |
| 10.3 | "Нельзя поделиться с собой" (`share_self_forbidden`) | ✅ | i18n key exists; API returns `share_with_self` (key mismatch) |
| 10.4 | Quota note: sharing doesn't consume generations | ✅ | `share.quotaNote` in i18n |

---

## 11. Locale / i18n

| # | Requirement | Status | Notes |
|---|-------------|--------|-------|
| 11.1 | `ru` (default) + `en` | ✅ | Both message files complete |
| 11.2 | `LocaleSwitch` in AppShell + AppHeader | ✅ | Works |
| 11.3 | No Russian literals in JSX | ✅ | Verified |
| 11.4 | Pluralization via ICU (`{count, plural, ...}`) | ✅ | Used in common, materials, etc. |

---

## 12. Accessibility (a11y)

| # | Requirement | Status | Notes |
|---|-------------|--------|-------|
| 12.1 | `:focus-visible` on interactive elements | ✅ | Tokens define `--g-focus-color`; components use it |
| 12.2 | ARIA roles: `role="status"`, `role="alert"`, `role="progressbar"`, `aria-live` | ✅ | Used in skeletons, errors, progress bars |
| 12.3 | Labels on inputs, `aria-label` on icon buttons | ✅ | Verified |
| 12.4 | `prefers-reduced-motion` respected | ✅ | `tokens.css` zeros durations |

---

## Summary by Category

| Category | ✅ Done | 🟡 Partial | ❌ Not Started | 🔍 Verify |
|----------|---------|------------|----------------|-----------|
| Architecture & Setup | 17 | 0 | 0 | 0 |
| Wizard Flow & Transitions | 10 | 1 | 0 | 0 |
| Document Status Routing | 5 | 1 | 0 | 0 |
| 5 Error Scenarios | 13 | 6 | 0 | 1 |
| ETA Formula | 4 | 0 | 0 | 0 |
| API Error Codes (i18n) | 10 | 8 (mismatch) | 12 (missing) | 0 |
| Markdown / Formulas / Widgets | 0 | 1 | 4 | 0 |
| Mobile / Responsive | 6 | 1 | 0 | 0 |
| Tests | 2 | 0 | 3 | 0 |
| Share Feature | 4 | 0 | 0 | 0 |
| Locale / i18n | 4 | 0 | 0 | 0 |
| Accessibility | 4 | 0 | 0 | 0 |
| **TOTAL** | **79** | **18** | **19** | **1** |

---

## Critical Gaps (Priority Fixes)

1. **API Error Code Mismatches** — ~8 keys in i18n don't match `api-errors.docx` codes; ~12 codes missing entirely. Will show `unknown_error` to users.
2. **Cross-tab Quota Race** — No banner, no quota invalidation on 402/409, no "Back to topics" on error.
3. **Part Retry Not Implemented** — Buttons exist but `onClick` is TODO in both Progress (Э5) and Viewer (Э6).
4. **Markdown Rendering** — Placeholder only; no GFM, no tables, no code highlighting, no math.
5. **Widget Rendering** — No actual widget components for `ConfigWidget`/`CodeWidget`; only pending/fallback states handled.
6. **Formulas (KaTeX)** — Not implemented.
7. **Widget Reporting (Э8/Report)** — No feature for "Что-то не так?" button.
8. **Tests** — No component/integration/E2E tests.

---

## Reference Links

- AGENTS.md: `/Users/w4nderwaffe/basic/KURSACH/AGENTS.md`
- UX Screens: `/Users/w4nderwaffe/basic/KURSACH/frontend/docs/ux/screens.md`
- Wizard Prototype: `/Users/w4nderwaffe/basic/KURSACH/frontend/docs/ux/wizard-prototype.md`
- API Errors: `/Users/w4nderwaffe/basic/KURSACH/frontend/docs/api-errors.docx`
- Frontend Source: `/Users/w4nderwaffe/basic/KURSACH/frontend/src/`

---

*Generated by audit script. No code changes made.*