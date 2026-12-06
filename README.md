# Grasp

English · [Русский](README.ru.md)

Grasp turns PDF, DOCX, Markdown, and public Google Docs into interactive study guides. Choose the topics and level, follow generation as it runs, and study the result with diagrams, formulas, and quizzes. Grant another user access to a finished guide using their email address.

## Try the demo

You need Git and Docker with the Compose plugin. From the repository root, start the same stack used for the browser tests.

```sh
docker compose -f infra/compose.e2e.yml up -d --build --wait --wait-timeout 120
```

Open [the sign-up page](http://localhost:13000/en/register), create an account, and upload the [sample Markdown lesson](frontend/e2e/fixtures/mathematics.md). Select **Multiplication** and choose **Novice**, **Standard**, and **Understand the topic**. Start generation, open the finished guide, step through the visualization, and try the quiz.

The demo uses a fixture model for the sample lesson. It requires no API key or MinIO license. Use the [development guide](docs/development.md) to generate study guides from your own files.

```sh
docker compose -f infra/compose.e2e.yml down
```

## How it works

The Next.js client connects to FastAPI. Celery handles parsing and generation in the background, and the browser receives progress through server-sent events. PostgreSQL with pgvector stores application data and widget embeddings, Redis carries background jobs and progress, and S3-compatible storage holds documents and images. A separate sandbox verifies synthesized widgets before the material viewer can display them.

## Documentation

The detailed guides are in Russian.

| Guide                                                | What it covers                                                                                                                          |
| ---------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| [Development and configuration](docs/development.md) | Full local stack, environment variables, model providers                                                                                |
| [Architecture](docs/architecture.md)                 | Services, document lifecycle, solver, quotas, progress                                                                                  |
| [Widgets and sandbox](docs/widgets.md)               | Primitive catalog, declarative programs, fallback behavior                                                                              |
| [Testing and CI](docs/testing.md)                    | Backend and frontend checks, Playwright, generated contracts                                                                            |
| [Deployment and operations](docs/operations.md)      | Release images, first rollout, monitoring, troubleshooting                                                                              |
| [Solver evaluation](docs/solver-evaluation.md)       | Existing benchmarks and the end-to-end evaluation proposed in [PR #40](https://github.com/upkero/interactive-learning-platform/pull/40) |

[Documentation index](docs/README.md)
