# Primitive library (SCRUM-123 / SCRUM-129)

The proposed cross-team contract is documented in [ADR-0010](../docs/adr/0010-primitive-contract.md).

`pnpm --filter @grasp/primitives storybook` opens the development showcase at
http://localhost:6006. Select **Primitives / Three frame**. This test fixture
adds two integers in three frames. It is not registered in the production
registry or sent to the resolver; the MVP selection belongs to section 3.4.

- **Add two**: automatic playback, continuing through inactive question frames.
- **Add zero**: predict whether adding zero increases the quantity.
- **Add one**: manual steps.
- **Invalid params**: a schema error instead of rendering the component.

Select an example and mode in Controls; switch `ru/en` and `light/dark` in the
toolbar. Actions records `step`, `predict` and `complete` events. Answer
buttons submit immediately, once per visit. Both correct and incorrect answers
unlock Next and reveal an explanation. Returning to a question resets the answer.

## Authoring

Each `src/primitives/<id>/index.ts` exports one `definePrimitive(...)` definition.
Add it to `src/registry.ts` and add a story for every named example. A definition
contains a Zod input schema, supported modes, translated label keys, component,
English description and 2–4 examples with `name`, `intent`, `mode`, `params`.

Descriptions explain domain concepts, when to select the primitive, and its
exclusions. An example intent is a realistic English resolver request. Every
schema field, including a discriminator, has English `.meta({ description })`; numbers and arrays have
explicit bounds and categorical strings use enums. Defaults are optional in the
exported input schema and are applied by `safeParse` before rendering.

Use `createStepPrimitive({ buildFrames, Scene, modes })` for a pure frame
builder and a scene renderer. No network, time or randomness in frame builders.
The shell renders an accessible fallback for empty sequences or sequences longer
than `MAX_FRAMES = 200`; the factory also catches errors while building frames.
The configured mode is fixed for the learner; an unsupported mode displays a
fallback. Parameter or externally configured mode changes reset the session; locale/theme
changes retain progress. Watch starts when visible, advances every 1200ms and
pauses at the final frame; reduced motion requires a manual start. Questions are
active in Predict, where Next is blocked until an answer.
Steps and Predict have no automatic playback control.

The public `StepControls` component also accepts optional `canAdvance`,
`showPlayback` and `playbackDisabled` props to control the Next button and
playback controls. Generated widgets should use this shared component when
they need step navigation, as required by checklist rule DS-04.

`labelKeys` lists all primitive-specific keys; common shell labels are supplied
by both exported dictionaries. `t` interpolates `{name}`, leaves missing values
visible, and warns about missing keys only in development.

## Consumer contract (application / backend handoff)

Application imports `getPrimitive` from `@grasp/primitives/registry` and the locale
from `@grasp/primitives/i18n/<locale>.json`. Resolve `primitive_id`, validate
`params` via `definition.paramsSchema.safeParse`, then render
`definition.component` with the parsed data, mode, labels and onEvent. Unknown
ids, invalid params or unsupported modes must use the application's fallback and
client logging. The application must also use an ErrorBoundary around each widget
to contain unforeseen scene-rendering errors. That integration is owned by the
application team. Since the package currently exports TypeScript sources, Next.js
consumers should add `@grasp/primitives` to `transpilePackages`.

`pnpm --filter @grasp/primitives catalog` produces canonical Draft 2020-12 input
schemas, examples, MVP modes, English descriptions and the existing design
checklist in `dist/catalog.json`. Its object shape is:

```json
{ "catalogVersion": 1, "design": {}, "primitives": [] }
```

`primitives` contains six registered production entries. This is
the published interface: backend consumes `catalog.primitives`, upserts by `id`,
and maps each `paramsSchema` to `params_schema`. `backend/resources/catalog.json` is an identical
generated delivery copy. After changing definitions, regenerate and copy:

```sh
pnpm --filter @grasp/primitives catalog
cp primitives/dist/catalog.json backend/resources/catalog.json
```

The backend image includes the resource. Its seeder reads `catalog.primitives`
and maps camelCase `paramsSchema` to the database field `params_schema`.
Backend tests validate examples with Python `Draft202012Validator` and check
the seeder against a generated non-empty fixture and the production catalog.
Frontend-side Ajv tests independently validate example schemas.

## Mobile question-panel contract

The question is in normal document flow below the scene/caption and above step
controls. At narrow widths options form a vertical list; no overlay, sticky panel
or focus trap. Keyboard focus stays on the navigation control on frame changes;
caption and answer feedback use polite live regions. Browser tests cover 320px
and both locales/themes. This is the proposed behavior for application-team
review, not a claim of team approval. Lead approval of the primitive contract is
also external to the implementation.

## Verification

```sh
pnpm --filter @grasp/primitives typecheck
pnpm --filter @grasp/primitives test
pnpm --filter @grasp/primitives test:coverage
pnpm --filter @grasp/primitives lint
pnpm --filter @grasp/primitives check:contrast
pnpm --filter @grasp/primitives build-storybook
pnpm --filter @grasp/primitives build-profile
pnpm --filter @grasp/primitives exec playwright install chromium
pnpm --filter @grasp/primitives test-storybook
```

The browser suite serves the static artifact on 127.0.0.1:6007, tests all demo
examples across three modes, two locales and two themes, and checks invalid
parameters and existing UI stories. CI uploads `design-system-storybook`; extract
and serve it over HTTP (opening index.html via file:// is not supported).

The `profiling.spec.ts` suite walks every transition in the 12-element bubble
sort, 16-element binary search and dense graph with 8 nodes, 28 links and 20
messages. Each scenario runs three times with the React production profiling
build. The Playwright HTML report includes the DevTools exports and commit
measurements with browser, runner and step numbers. CI uploads the report as
`storybook-test-report`, including when the 16 ms threshold fails.

## Production primitives

| ID | Input and behavior | Modes |
| --- | --- | --- |
| `array-ops` | Bubble/insertion/selection sorting (1–12 values), binary search (1–16); search displays a sorted copy first | watch, steps, predict |
| `graph-messages` | 2–8 participants, linked transmissions, loss and explicit retries, up to 20 messages | watch, steps, predict |
| `tree-ops` | BST, AVL, min heap or B-tree (order 3–5 = maximum children), up to 15 unique initial keys and six insert/delete operations | watch, steps, predict |
| `state-machine` | 2–12 states, deterministic transitions and an event sequence; an invalid event produces an error frame and stops | watch, steps, predict |
| `lane-timeline` | FCFS, non-preemptive SJF, Round Robin, or explicit run/wait/lock intervals | watch, steps, predict |
| `param-plot` | 1–4 named whitelisted curves, domain 1–20, linear/log **horizontal** axis and linear vertical axis | watch, predict |

Every component has its own schema, pure frame builder, SVG scene and Storybook
examples. Arrays wrap into indexed rows of four cells to keep maximum inputs
readable on phones; the accessible name includes the full current array. Binary
search shows its target throughout the trace, including the final frame. String
captions are bounded to 32 Unicode code points in both runtimes. Relational
constraints (unique ids, existing endpoints, deterministic transitions, interval
ordering and plot domain) are exported as versioned `x-grasp-constraints` data.
The frame builders and backend `validate_primitive_params` interpret the same
rules. `ConfigValidator` checks these relationships before the cheap model call;
vanilla JSON Schema validation alone does not establish them. Shared positive
and negative payloads in `backend/tests/support/fixtures/primitives/semantic_cases.json`
exercise both interpreters. `createStepPrimitive` applies schema defaults before
passing parameters to both the builder and the scene. Consumers must keep the
existing fallback/ErrorBoundary contract.

Graph delivery questions require a visible `channelState` (`open` or `blocked`)
that determines the result; `lost` must agree with this optional condition. The
condition is shown before the question, and the delivery/loss outcome only on
the next frame. An arbitrary `lost` flag without a public condition is not a
prediction question. Sender/retry guesses are not generated from hidden future
messages. Without a visible condition the schedule plays without questions.
Timeline intervals use solid/diagonal/cross-hatched fills, distinct borders and
a translated run/wait/lock legend, including while they are active. In Predict,
computed schedules show the policy and process inputs up front, and reveal
each dispatch when the learner advances to its frame. Explicit intervals
present a reading question with the full timeline visible.

Scheduling uses input order to break equal priorities. Arrivals at the end of
a Round Robin slice join the queue before the current process is requeued.
CPU durations are bounded at 20 per process so all dispatch boundaries fit
within the frame budget. Explicit concurrent intervals are preserved; prediction
questions ask for the running process only when exactly one exists.

Trees use set semantics: duplicate insertion and deletion of an absent key are
no-ops. Min-heap deletion accepts a key. B-tree non-root minimum key count is
`ceil(order / 2) - 1`. Tree traces record actual immutable before/after snapshots
for each rotation, heap swap, split, borrow, merge and root collapse. Intermediate
frames have `settled: false` and a visible intermediate-state label; AVL balance,
heap order and B-tree occupancy may temporarily be violated during a repair.
Connectedness, unique identities/keys, search ordering and key conservation are
checked on every frame; full balancing/occupancy invariants are checked at each
completed operation (`settled: true`). Heap shape remains complete throughout.
Questions compare the root keys with the immediate next mutation snapshot.
Empty trees render an explicit empty scene. Stable key identities survive movement.

Plot throughput is `factor*x/(x+scale)`, hit rate is
`factor*(1-exp(-x/scale))`; these are illustrative saturation models, not measured
system performance. Other functions are `factor*x`, `factor*x*log2(x)`,
`factor*x*x`, and `factor*2**x`. Arbitrary expressions are never executed.
Equal maxima use a dedicated answer option with relative tolerance `1e-9`.
The argument is quantised before evaluation, so captions, questions, samples and
markers all refer to the same X. Exact endpoints and sub-cent domains retain
full precision instead of rounding outside the domain.

Prediction questions are selected evenly with `pickQuestions`, without mutating
the frame sequence. Dynamic answer values use optional `labelVars`, an additive
extension of the existing question-option interface. All interface strings are
translated; domain labels remain supplied by parameters.

## Acceptance probes

ADR-0010 specifies the constraint format/version and validation order. Normative
frame invariants are in `docs/requirements/primitive-mvp-frames.txt`. Tree models
are separated into BST, AVL, heap and B-tree modules; the recorder owns snapshots
and questions, the layout module owns geometry, and `frames.ts` orchestrates them.

The property tests check structural invariants on every frame, complete-operation
invariants, independent prefix/final results, deterministic output and `MAX_FRAMES`. CI enforces 90% coverage
per frame-builder file for lines, statements, functions and branches.
Browser tests exercise every example/mode with both locales, themes and widths
320/800, reduced motion and keyboard prediction, plus axe and screenshots.
Each example/mode traverses every intermediate frame and saves its initial/final
screenshots for every locale/theme/width combination, plus the first prediction
question when present. Dedicated regressions check before/after SVG topology and
Back navigation for rotation, sifting and B-tree splitting. SVG text is checked
against viewport bounds. Files are grouped under
`test-results/screenshots/primitives/<id>/<example>/<mode>/`; the HTML Playwright
report includes the same images as attachments. These are review artifacts,
not approved visual baselines: inspect them for overlaps and legibility.
Maximum-size array and graph scenarios traverse every frame, including the
most populated states. The performance test records rendering and commit
separately. For every root commit, the interval from React Profiler `commitTime`
to the real DevTools `onCommitFiberRoot` callback (before DevTools processes it)
is a conservative upper bound: it includes DOM mutations, layout effects and
some post-layout bookkeeping. Every transition must have a recorded root commit
whose bound is below 16ms. Render `actualDuration` is checked separately.
Native React Performance Tracks `Scheduler / Commit` endpoints are retained and
also checked against 16ms. React omits native intervals whose endpoints round to
the same clock tick, so their absence does not mean the root failed to commit;
the root boundary measurement remains mandatory even for these tiny commits.
The profiling document uses COOP/COEP and asserts cross-origin isolation for
higher-resolution timestamps. A regression inserts 24ms of layout work and
verifies that commit timing includes it. Mounts are exported separately.
See [React Performance Tracks](https://react.dev/reference/dev-tools/react-performance-tracks)
and [Chrome timer precision](https://developer.chrome.com/blog/cross-origin-isolated-hr-timers).
A separate harness
connects the real React DevTools 8 backend and store before mounting React DOM;
tests attach an importable v5 DevTools profile and a per-transition metric log.
Mounting and update phases remain distinct. Run `pnpm build-profile` after
`pnpm build-storybook` before the complete Playwright suite.

`backend/tests/support/fixtures/primitives/acceptance.json` contains three authored
reference intents per family. Unit tests validate all 18 references against the
published schemas. They are **not** MainPass-generated corpus measurements.
To probe the actual ConfigAssembler with the configured model (no DB required):

```sh
cd backend
RUN_PRIMITIVES_LIVE=1 uv run pytest -m live tests/live/test_primitives_live.py -v
```

This explicit live run requires an available provider and can incur model usage.
It is excluded from normal CI and must not be reported as passed when skipped.
The current research corpus lives in the separate coverage-research work; repeat
acceptance with reviewed corpus intents when integrating those results.

### Completing the corpus criterion

The local `feat/SCRUM-114-mvp-proposals` research snapshot contains
`hypotheses.jsonl`, not a MainPass export. Its README explicitly says SCRUM-116
has not run. In addition, its existing full-fit labels do not supply three
suitable intents for every primitive. Do not relabel those hypotheses as real
model output or copy the authored smoke cases into the corpus.

Once research 3.1 supplies the real export and reviewed fit labels, prepare a
separate corpus suite without changing the existing smoke scenarios. From
`backend`, run:

```sh
uv run python -m evals.primitives_corpus \
  --intents /path/to/research/intents.jsonl \
  --labels /path/to/research/labels.csv \
  --output /tmp/grasp-primitives-corpus-cases.json
PRIMITIVES_CORPUS_CASES=/tmp/grasp-primitives-corpus-cases.json \
  RUN_PRIMITIVES_LIVE=1 uv run pytest -m live tests/live/test_primitives_live.py \
  -v --junitxml=/tmp/grasp-primitives-corpus-live.xml
```

The JSONL starts with the research 3.1.2 header containing `model` and `prompt_sha`.
The current research importer also requires `provenance: "main_pass"` in the
header; compatibility is checked against `evals.coverage.read_intents`.
Explicit hypothetical/mixed provenance is rejected. `params_hint` may be an
object, string or null. Objects become JSON text before constructing the
resolver directive and prompt; lists and scalar non-string hints are rejected. Each following row contains `intent_id`, `chapter_id`, `intent`
and `source_span`, optionally `mode_hint` and `params_hint`. The CSV has
`intent_id,candidate,fit` columns. Labels must be reviewed against the current
implementations: e.g. a directory traversal is not a BST insertion/deletion.
The adapter selects three `full` records per primitive deterministically,
preserves intent text and quotations, and records input hashes. Missing families,
duplicate ids, absent provenance or hypothetical records fail before API calls.
Provenance metadata documents the export; it is not proof of authenticity.
The assembler still chooses freely from the full catalog, without a primitive
hint derived from the expected label.

### Final local checks and CI

Use Node 22 and pnpm 9, matching CI. From the repository root:

```sh
pnpm --filter @grasp/primitives typecheck
pnpm --filter @grasp/primitives lint
pnpm --filter @grasp/primitives check:contrast
pnpm --filter @grasp/primitives test:coverage
pnpm --filter @grasp/primitives build-storybook
pnpm --filter @grasp/primitives build-profile
pnpm --filter @grasp/primitives exec playwright install chromium
pnpm --filter @grasp/primitives test-storybook
pnpm --filter @grasp/primitives exec playwright show-report
```

Review the screenshot attachments at 320px and 800px, including prediction
questions. `test-storybook` starts its static server itself. Browser tests also
record maximum-size array/graph timings; these measurements are specific to the
machine running them. CI uploads coverage, screenshots and the Playwright HTML
report (browser artifacts are uploaded on test failure too).

CI [#316](https://github.com/upkero/interactive-learning-platform/actions/runs/47110957766)
validated commit `45cdc0c03b3169d542182fc7d874d1087d2a2ca1` on 2026-12-03:
**221 primitive unit tests**, **130 browser tests**, **2482 backend tests**
(one skipped), and **160 repeated quota checks** passed. All four container
images built. The workflow's e2e task is a placeholder.

Each frame builder and extracted tree module exceeded the per-file 90% coverage
threshold for all four metrics. In this run every file reached 100% lines,
statements and functions, with at least 97.56% branches. Typecheck, lint,
contrast, catalog synchronization, Ruff, full Mypy, OpenAPI and migration checks
passed. Shared tests cover 35 parameter relationships and 37 rule-format cases;
the backend CI unit selection includes the grammar and corpus modules.

All-frame browser traversal covers locales/themes and widths 320/800. Ten
critical PNG references cover graph directions/label separation and precise
plot axes. Maximum-size scenarios also export real React DevTools profiles for
every navigation transition and enforce 16ms separately on React render
`actualDuration`, the conservative root commit bound and reported native
`Scheduler / Commit` intervals.
The profile and metric logs are attachments in the `storybook-test-report`
artifact. The `*-react-commit-phase.json` attachment contains root commit boundaries, native intervals, React version,
cross-origin isolation status, per-transition commits and separate mount measurements.

The report records its measured SHA explicitly in
[`acceptance-report.json`](acceptance-report.json). Authored live scenarios and
the separate real-corpus acceptance criterion have their own provenance and
status in that report.

Compose imports the published catalog through the mandatory `primitive-catalog`
service after migrations and before API/worker/beat/demo seed. The production
overlay uses the same backend image for migration, import and consumers. Repeat
imports update definitions by id and preserve extra demo records. Invalid rule
metadata stops startup instead of being interpreted from a malformed catalog.

Readability regressions use committed PNG references and explicit assertions for
message direction, non-overlapping labels, distinct accurate tick labels and
separated endpoint coordinates at 320/800px. See
`docs/reviews/SCRUM-129-delivery.txt` for the grouped delivery rationale, an
independent tree review scope, profiling evidence and corpus contract details.


Graph labels are checked against conservative SVG bounds and against each
other before choosing their presentation. When identifiers/captions do not fit,
nodes use numbered badges and a key renders the complete identifiers and names
as wrapping HTML text at the normal interface font size. The complete message
label uses the same wrapping flow. No characters are dropped and the 32 Unicode
code-point schema limits are retained. The shell caption wraps long tokens too.
`graph-labels.spec.ts` covers two/eight participants, 32-character wide ASCII
names, 32-code-point Unicode identifiers, maximum-length message labels and all
41 frames at 320/800px in both locales/themes. It checks actual text rectangles,
full-string preservation, absence of intersections and horizontal overflow, and
Back navigation; boundary screenshots are attached to the browser report.
