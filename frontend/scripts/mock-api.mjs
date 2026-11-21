#!/usr/bin/env node
// Mock API server for Grasp frontend development
// Runs on port 8000, proxied by Next.js rewrites (next.config.ts)
// Handles all endpoints needed for E1–E8 screens

import express from "express";
import cors from "cors";
import cookieParser from "cookie-parser";
import { v4 as uuidv4 } from "uuid";

const app = express();
const PORT = 8000;

app.use(
  cors({
    origin: "http://localhost:3000",
    credentials: true,
  })
);
app.use(express.json());
app.use(express.urlencoded({ extended: true }));
app.use(cookieParser());

// In-memory stores
const users = new Map();
const sessions = new Map(); // sessionId -> { userId, email, locale }
const documents = new Map();
const parts = new Map();
const quizzes = new Map();
const quizAttempts = new Map();

// Seed data
const seedUser = {
  id: uuidv4(),
  email: "demo@grasp.app",
  password: "password123", // In real app, this would be hashed
  display_name: "Demo User",
  locale: "ru",
  notify_email: true,
  created_at: new Date().toISOString(),
};
users.set(seedUser.email, seedUser);

// Seed document
const seedDocId = uuidv4();
const seedPartIds = [uuidv4(), uuidv4(), uuidv4()];
documents.set(seedDocId, {
  id: seedDocId,
  title: "Введение в машинное обучение",
  status: "done",
  page_count: 42,
  role: "owner",
  source_url: null,
  shared_with: [],
  parts: seedPartIds.map((id, idx) => ({
    id,
    index: idx,
    title:
      idx === 0
        ? "Основы ML"
        : idx === 1
          ? "Обучение с учителем"
          : "Обучение без учителя",
    status: "published",
  })),
  error_code: null,
  created_at: new Date(Date.now() - 86400000).toISOString(),
  updated_at: new Date().toISOString(),
});

// Seed parts with rich content
const markdownContent = `
# Основы машинного обучения

Машинное обучение (Machine Learning, ML) — это раздел искусственного интеллекта, посвященный алгоритмам, которые учатся на данных.

## Основные понятия

### Обучение с учителем (Supervised Learning)

При обучении с учителем модель обучается на размеченных данных. Каждый пример имеет входные признаки \\( x \\) и целевую переменную \\( y \\).

**Примеры задач:**
- Классификация: определение класса объекта
- Регрессия: предсказание непрерывного значения

### Обучение без учителя (Unsupervised Learning)

Здесь данные не имеют разметки. Цель — найти скрытые структуры.

$$ J(\\theta) = \\frac{1}{2m} \\sum_{i=1}^{m} (h_\\theta(x^{(i)}) - y^{(i)})^2 $$

Где \\( m \\) — количество примеров, \\( h_\\theta(x) \\) — гипотеза модели.

## Таблица сравнения методов

| Метод | Тип | Сложность | Применение |
|-------|-----|-----------|------------|
| Линейная регрессия | Supervised | O(n) | Прогнозирование цен |
| Логистическая регрессия | Supervised | O(n) | Бинарная классификация |
| K-means | Unsupervised | O(kni) | Кластеризация |
| PCA | Unsupervised | O(n³) | Снижение размерности |

## Пример кода

\`\`\`python
import numpy as np
from sklearn.linear_model import LinearRegression

# Генерация данных
X = np.array([[1], [2], [3], [4], [5]])
y = np.array([2, 4, 5, 4, 5])

# Обучение модели
model = LinearRegression()
model.fit(X, y)

# Предсказание
print(f"Коэффициент: {model.coef_[0]:.2f}")
print(f"Перехват: {model.intercept_:.2f}")
\`\`\`

## Ключевые термины

- **Признак (Feature)** — измеримое свойство объекта
- **Целевая переменная (Target)** — то, что мы предсказываем
- **Модель** — математическая функция \\( f(x) \\approx y \\)
- **Функция потерь (Loss)** — мера ошибки модели

> Машинное обучение — это не магия, а статистика на стероидах.
`;

seedPartIds.forEach((partId, idx) => {
  parts.set(partId, {
    id: partId,
    document_id: seedDocId,
    index: idx,
    title:
      idx === 0
        ? "Основы ML"
        : idx === 1
          ? "Обучение с учителем"
          : "Обучение без учителя",
    status: "published",
    content: {
      markdown: markdownContent,
      schema_version: 1,
      title:
        idx === 0
          ? "Основы ML"
          : idx === 1
            ? "Обучение с учителем"
            : "Обучение без учителя",
      key_terms: [
        "Признак (Feature)",
        "Целевая переменная (Target)",
        "Модель",
        "Функция потерь (Loss)",
        "Обучение с учителем",
        "Обучение без учителя",
      ],
      sections: [
        {
          anchor: "osnovy-mashinnogo-obucheniya",
          title: "Основы машинного обучения",
          topic_id: null,
          page: 1,
          source_span: { start: 0, end: 100 },
        },
        {
          anchor: "osnovnye-ponyatiya",
          title: "Основные понятия",
          topic_id: null,
          page: 2,
          source_span: { start: 100, end: 500 },
        },
        {
          anchor: "obuchenie-s-uchitelem",
          title: "Обучение с учителем",
          topic_id: null,
          page: 3,
          source_span: { start: 500, end: 1000 },
        },
        {
          anchor: "obuchenie-bez-uchitelya",
          title: "Обучение без учителя",
          topic_id: null,
          page: 5,
          source_span: { start: 1000, end: 1500 },
        },
      ],
      images: {
        "img-1": {
          image_id: "img-1",
          url: "https://picsum.photos/seed/ml-diagram/800/400",
          caption: "Схема процесса машинного обучения",
        },
        "img-2": {
          image_id: "img-2",
          url: "https://picsum.photos/seed/linear-regression/800/400",
          caption: "Визуализация линейной регрессии",
        },
      },
      quizzes: [
        {
          type: "single_choice",
          key: "q1",
          prompt: "Что такое признак (feature) в машинном обучении?",
          ref: "section-1",
          options: [
            { id: "a", text: "Измеримое свойство объекта" },
            { id: "b", text: "То, что мы предсказываем" },
            { id: "c", text: "Математическая функция" },
            { id: "d", text: "Мера ошибки модели" },
          ],
        },
        {
          type: "multiple_choice",
          key: "q2",
          prompt:
            "Какие из перечисленных методов относятся к обучению с учителем?",
          ref: "section-2",
          options: [
            { id: "a", text: "Линейная регрессия" },
            { id: "b", text: "K-means" },
            { id: "c", text: "Логистическая регрессия" },
            { id: "d", text: "PCA" },
          ],
        },
        {
          type: "numeric",
          key: "q3",
          prompt:
            "Сколько примеров обучающей выборки использовано в формуле MSE выше?",
          ref: "section-2",
          unit: "примеров",
        },
        {
          type: "ordering",
          key: "q4",
          prompt: "Расположите этапы ML-пайплайна в правильном порядке:",
          ref: "section-1",
          items: [
            { id: "a", text: "Сбор данных" },
            { id: "b", text: "Предобработка" },
            { id: "c", text: "Обучение модели" },
            { id: "d", text: "Оценка качества" },
          ],
        },
      ],
      widgets: {
        "widget-1": {
          kind: "config",
          widget_id: "widget-1",
          title: "Интерактивная визуализация линейной регрессии",
          status: "ready",
          primitive_id: "linear-regression-plot",
          mode: "interactive",
          params: {
            n_samples: 100,
            noise: 0.1,
            show_true_line: true,
          },
        },
        "widget-2": {
          kind: "code",
          widget_id: "widget-2",
          title: "K-means кластеризация в реальном времени",
          status: "ready",
          compiled_js: 'console.log("K-means widget loaded");',
          labels: { x: "Признак 1", y: "Признак 2" },
        },
        "widget-3": {
          status: "pending",
          title: "Генератор синтетических данных",
          fallback: { type: "text", text: "Виджет формируется..." },
        },
      },
      sources: {
        "source-1": { start: 0, end: 500 },
        "source-2": { start: 500, end: 1200 },
      },
    },
    created_at: new Date(Date.now() - 86400000).toISOString(),
    updated_at: new Date().toISOString(),
  });
});

// Seed quizzes for each part
seedPartIds.forEach((partId) => {
  quizzes.set(partId, [
    {
      type: "single_choice",
      key: "q1",
      prompt: "Что такое признак (feature) в машинном обучении?",
      ref: "section-1",
      options: [
        { id: "a", text: "Измеримое свойство объекта" },
        { id: "b", text: "То, что мы предсказываем" },
        { id: "c", text: "Математическая функция" },
        { id: "d", text: "Мера ошибки модели" },
      ],
    },
    {
      type: "multiple_choice",
      key: "q2",
      prompt: "Какие из перечисленных методов относятся к обучению с учителем?",
      ref: "section-2",
      options: [
        { id: "a", text: "Линейная регрессия" },
        { id: "b", text: "K-means" },
        { id: "c", text: "Логистическая регрессия" },
        { id: "d", text: "PCA" },
      ],
    },
    {
      type: "numeric",
      key: "q3",
      prompt:
        "Сколько примеров обучающей выборки использовано в формуле MSE выше?",
      ref: "section-2",
      unit: "примеров",
    },
    {
      type: "ordering",
      key: "q4",
      prompt: "Расположите этапы ML-пайплайна в правильном порядке:",
      ref: "section-1",
      items: [
        { id: "a", text: "Сбор данных" },
        { id: "b", text: "Предобработка" },
        { id: "c", text: "Обучение модели" },
        { id: "d", text: "Подбор гиперпараметров" },
      ],
    },
  ]);
});

// Helper functions
function getUserFromCookie(req) {
  const sessionId = req.cookies?.grasp_session;
  if (!sessionId) return null;
  return sessions.get(sessionId) || null;
}

function requireAuth(req, res) {
  const user = getUserFromCookie(req);
  if (!user) {
    res.status(401).json({
      error_code: "not_authenticated",
      detail: "Authentication required",
    });
    return null;
  }
  return user;
}

function createSession(user) {
  const sessionId = uuidv4();
  sessions.set(sessionId, {
    userId: user.id,
    email: user.email,
    locale: user.locale,
  });
  return sessionId;
}

// ========== AUTH ENDPOINTS ==========

app.post("/api/v1/auth/login", (req, res) => {
  const { email, password } = req.body;
  const user = users.get(email);

  if (!user || user.password !== password) {
    return res.status(401).json({
      error_code: "invalid_credentials",
      detail: "Invalid email or password",
    });
  }

  const sessionId = createSession(user);
  res.cookie("grasp_session", sessionId, {
    httpOnly: true,
    secure: false,
    sameSite: "lax",
    maxAge: 30 * 24 * 60 * 60 * 1000, // 30 days
  });

  res.json({
    id: user.id,
    email: user.email,
    display_name: user.display_name,
    locale: user.locale,
    created_at: user.created_at,
  });
});

app.post("/api/v1/auth/register", (req, res) => {
  const { email, password, display_name } = req.body;

  if (users.has(email)) {
    return res.status(409).json({
      error_code: "email_taken",
      detail: "Email already registered",
    });
  }

  if (password.length < 8) {
    return res.status(422).json({
      error_code: "password_too_short",
      detail: "Password must be at least 8 characters",
    });
  }

  const newUser = {
    id: uuidv4(),
    email,
    password, // In production: hash this
    display_name: display_name || null,
    locale: "ru",
    notify_email: true,
    created_at: new Date().toISOString(),
  };
  users.set(email, newUser);

  const sessionId = createSession(newUser);
  res.cookie("grasp_session", sessionId, {
    httpOnly: true,
    secure: false,
    sameSite: "lax",
    maxAge: 30 * 24 * 60 * 60 * 1000,
  });

  res.status(201).json({
    id: newUser.id,
    email: newUser.email,
    display_name: newUser.display_name,
    locale: newUser.locale,
    created_at: newUser.created_at,
  });
});

app.post("/api/v1/auth/logout", (req, res) => {
  const sessionId = req.cookies?.grasp_session;
  if (sessionId) {
    sessions.delete(sessionId);
  }
  res.clearCookie("grasp_session");
  res.json({ status: "ok" });
});

app.get("/api/v1/me", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const userData = users.get(user.email);
  res.json({
    id: userData.id,
    email: userData.email,
    display_name: userData.display_name,
    locale: userData.locale,
    notify_email: userData.notify_email,
    last_answers: null,
  });
});

app.patch("/api/v1/me", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const { display_name, locale, notify_email } = req.body;
  const userData = users.get(user.email);

  if (display_name !== undefined) userData.display_name = display_name;
  if (locale !== undefined) userData.locale = locale;
  if (notify_email !== undefined) userData.notify_email = notify_email;

  users.set(user.email, userData);

  res.json({
    id: userData.id,
    email: userData.email,
    display_name: userData.display_name,
    locale: userData.locale,
    notify_email: userData.notify_email,
    last_answers: null,
  });
});

// ========== QUOTA ==========

app.get("/api/v1/me/quota", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  res.json({
    available: 42,
    monthly_limit: 100,
    period_start: new Date(Date.now() - 15 * 86400000)
      .toISOString()
      .split("T")[0],
    period_end: new Date(Date.now() + 15 * 86400000)
      .toISOString()
      .split("T")[0],
  });
});

// ========== MATERIALS LIST ==========

app.get("/api/v1/me/materials", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const filter = req.query.filter || "all";
  let docs = Array.from(documents.values());

  if (filter === "mine") {
    docs = docs.filter((d) => d.role === "owner");
  } else if (filter === "shared") {
    docs = docs.filter((d) => d.role === "shared");
  }

  res.json(
    docs.map((d) => ({
      document_id: d.id,
      title: d.title,
      status: d.status,
      source_type: "pdf",
      parts_total: d.parts.length,
      parts_published: d.parts.filter((p) => p.status === "published").length,
      parts_failed: d.parts.filter((p) => p.status === "failed").length,
      role: d.role,
      shared_by_email: d.role === "shared" ? "owner@grasp.app" : null,
      updated_at: d.updated_at,
    }))
  );
});

// ========== DOCUMENT UPLOAD ==========

app.post("/api/v1/documents", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  // Mock file upload - just create a document
  const docId = uuidv4();
  const newDoc = {
    id: docId,
    title: req.body.title || "Untitled Document",
    status: "parsing",
    page_count: null,
    role: "owner",
    source_url: null,
    shared_with: [],
    parts: [],
    error_code: null,
    created_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  };
  documents.set(docId, newDoc);

  // Simulate async parsing -> parsed
  setTimeout(() => {
    const doc = documents.get(docId);
    if (doc) {
      doc.status = "parsed";
      doc.page_count = 25;
      doc.parts = [
        { id: uuidv4(), index: 0, title: "Chapter 1", status: "queued" },
        { id: uuidv4(), index: 1, title: "Chapter 2", status: "queued" },
      ];
      doc.updated_at = new Date().toISOString();
      documents.set(docId, doc);
    }
  }, 2000);

  res.status(201).json({
    id: docId,
    status: "uploaded",
  });
});

// ========== DOCUMENT GET ==========

app.get("/api/v1/documents/:id", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const doc = documents.get(req.params.id);
  if (!doc) {
    return res.status(404).json({
      error_code: "document_not_found",
      detail: "Document not found",
    });
  }

  res.json(doc);
});

// ========== DOCUMENT TOPICS ==========

app.get("/api/v1/documents/:id/topics", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const doc = documents.get(req.params.id);
  if (!doc) {
    return res.status(404).json({
      error_code: "document_not_found",
      detail: "Document not found",
    });
  }

  res.json({
    topics: [
      {
        id: "topic-1",
        title: "Основы ML",
        level: 0,
        tokens: 1500,
        children: [
          {
            id: "topic-1-1",
            title: "История ML",
            level: 1,
            tokens: 500,
            children: [],
          },
          {
            id: "topic-1-2",
            title: "Типы обучения",
            level: 1,
            tokens: 1000,
            children: [],
          },
        ],
      },
      {
        id: "topic-2",
        title: "Обучение с учителем",
        level: 0,
        tokens: 2000,
        children: [
          {
            id: "topic-2-1",
            title: "Линейные модели",
            level: 1,
            tokens: 800,
            children: [],
          },
          {
            id: "topic-2-2",
            title: "Деревья решений",
            level: 1,
            tokens: 1200,
            children: [],
          },
        ],
      },
      {
        id: "topic-3",
        title: "Обучение без учителя",
        level: 0,
        tokens: 1800,
        children: [
          {
            id: "topic-3-1",
            title: "Кластеризация",
            level: 1,
            tokens: 1000,
            children: [],
          },
          {
            id: "topic-3-2",
            title: "Снижение размерности",
            level: 1,
            tokens: 800,
            children: [],
          },
        ],
      },
    ],
  });
});

// ========== DOCUMENT PLAN ==========

app.post("/api/v1/documents/:id/plan", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const { topic_ids } = req.body;
  const selectedTopics = topic_ids?.length || 3;
  const cost = selectedTopics;

  res.json({
    available: 42,
    cost,
    parts: [
      { index: 0, title: "Основы ML", tokens: 1500 },
      { index: 1, title: "Обучение с учителем", tokens: 2000 },
      { index: 2, title: "Обучение без учителя", tokens: 1800 },
    ].slice(0, selectedTopics),
  });
});

// ========== DOCUMENT GENERATE ==========

app.post("/api/v1/documents/:id/generate", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const doc = documents.get(req.params.id);
  if (!doc) {
    return res.status(404).json({
      error_code: "document_not_found",
      detail: "Document not found",
    });
  }

  if (doc.status === "generating") {
    return res.status(409).json({
      error_code: "generation_conflict",
      detail: "Generation already in progress",
    });
  }

  const { topic_ids } = req.body;
  const partIds = topic_ids?.map(() => uuidv4()) || seedPartIds.slice(0, 3);

  doc.status = "generating";
  doc.parts = partIds.map((pid, idx) => ({
    id: pid,
    index: idx,
    title:
      idx === 0
        ? "Основы ML"
        : idx === 1
          ? "Обучение с учителем"
          : "Обучение без учителя",
    status: "queued",
  }));
  doc.updated_at = new Date().toISOString();
  documents.set(req.params.id, doc);

  // Create part records
  partIds.forEach((pid, idx) => {
    parts.set(pid, {
      id: pid,
      document_id: req.params.id,
      index: idx,
      title:
        idx === 0
          ? "Основы ML"
          : idx === 1
            ? "Обучение с учителем"
            : "Обучение без учителя",
      status: "queued",
      content: null,
    });
  });

  res.status(202).json({
    available: 39,
    cost: partIds.length,
    document_id: req.params.id,
    part_ids: partIds,
  });
});

// ========== PART GET ==========

app.get("/api/v1/parts/:id", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const part = parts.get(req.params.id);
  if (!part) {
    return res.status(404).json({
      error_code: "part_not_found",
      detail: "Part not found",
    });
  }

  res.json(part);
});

// ========== PART RETRY ==========

app.post("/api/v1/parts/:id/retry", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const part = parts.get(req.params.id);
  if (!part) {
    return res.status(404).json({
      error_code: "part_not_found",
      detail: "Part not found",
    });
  }

  // Reset to queued, then simulate generation
  part.status = "queued";
  parts.set(req.params.id, part);

  // Update document status if needed
  const doc = documents.get(part.document_id);
  if (doc) {
    const docPart = doc.parts.find((p) => p.id === req.params.id);
    if (docPart) docPart.status = "queued";
    doc.status = "generating";
    documents.set(part.document_id, doc);
  }

  // Simulate async generation
  setTimeout(() => {
    const updatedPart = parts.get(req.params.id);
    if (updatedPart) {
      updatedPart.status = "published";
      updatedPart.content = {
        markdown: "# Retried Part\n\nContent generated after retry.",
        schema_version: 1,
        title: updatedPart.title,
        key_terms: ["Retry", "Generation"],
        sections: [],
        images: {},
        quizzes: [],
        widgets: {},
        sources: {},
      };
      parts.set(req.params.id, updatedPart);

      // Update document
      const d = documents.get(updatedPart.document_id);
      if (d) {
        const dp = d.parts.find((p) => p.id === req.params.id);
        if (dp) dp.status = "published";
        const allPublished = d.parts.every((p) => p.status === "published");
        d.status = allPublished ? "done" : "generating";
        d.updated_at = new Date().toISOString();
        documents.set(updatedPart.document_id, d);
      }
    }
  }, 3000);

  res.json({ status: "ok" });
});

// ========== PROGRESS SSE ==========

app.get("/api/v1/documents/:id/progress/stream", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  res.setHeader("Content-Type", "text/event-stream");
  res.setHeader("Cache-Control", "no-cache");
  res.setHeader("Connection", "keep-alive");
  res.flushHeaders();

  let eventId = 0;
  const sendEvent = (event, data) => {
    eventId++;
    res.write(
      `id: ${eventId}\nevent: ${event}\ndata: ${JSON.stringify(data)}\n\n`
    );
  };

  const doc = documents.get(req.params.id);
  if (!doc) {
    sendEvent("error", { message: "Document not found" });
    return res.end();
  }

  const partIds = doc.parts.map((p) => p.id);
  let currentPartIndex = 0;
  let stage = 0;

  const stages = [
    {
      event: "stage_start",
      data: { stage: "parsing", message: "Parsing document..." },
    },
    {
      event: "stage_complete",
      data: { stage: "parsing", message: "Parsing complete" },
    },
    {
      event: "stage_start",
      data: { stage: "planning", message: "Planning generation..." },
    },
    {
      event: "stage_complete",
      data: { stage: "planning", message: "Planning complete" },
    },
  ];

  const interval = setInterval(() => {
    if (stage < stages.length) {
      sendEvent(stages[stage].event, stages[stage].data);
      stage++;
      return;
    }

    // Part generation stages
    if (currentPartIndex < partIds.length) {
      const partId = partIds[currentPartIndex];
      const part = parts.get(partId);

      if (part.status === "queued") {
        part.status = "main_pass";
        parts.set(partId, part);
        sendEvent("part_status", { part_id: partId, status: "main_pass" });
      } else if (part.status === "main_pass") {
        part.status = "resolving";
        parts.set(partId, part);
        sendEvent("part_status", { part_id: partId, status: "resolving" });
      } else if (part.status === "resolving") {
        part.status = "assembling";
        parts.set(partId, part);
        sendEvent("part_status", { part_id: partId, status: "assembling" });
      } else if (part.status === "assembling") {
        part.status = "published";
        // Add rich content
        part.content = {
          markdown: markdownContent,
          schema_version: 1,
          title: part.title,
          key_terms: [
            "Признак (Feature)",
            "Целевая переменная (Target)",
            "Модель",
            "Функция потерь (Loss)",
          ],
          sections: [
            {
              anchor: "intro",
              title: "Введение",
              topic_id: null,
              page: 1,
              source_span: { start: 0, end: 200 },
            },
            {
              anchor: "supervised",
              title: "Обучение с учителем",
              topic_id: "topic-2",
              page: 3,
              source_span: { start: 200, end: 800 },
            },
          ],
          images: {
            "img-1": {
              image_id: "img-1",
              url: "https://picsum.photos/seed/ml-diagram/800/400",
              caption: "ML Diagram",
            },
          },
          quizzes: quizzes.get(partId) || [],
          widgets: {
            "widget-1": {
              kind: "config",
              widget_id: "widget-1",
              title: "Interactive Regression Plot",
              status: "ready",
              primitive_id: "linear-regression-plot",
              mode: "interactive",
              params: { n_samples: 100, noise: 0.1 },
            },
            "widget-2": {
              kind: "code",
              widget_id: "widget-2",
              title: "K-means Demo",
              status: "ready",
              compiled_js: 'console.log("widget loaded")',
              labels: { x: "Feature 1", y: "Feature 2" },
            },
            "widget-3": {
              status: "pending",
              title: "Data Generator",
              fallback: { type: "text", text: "Generating..." },
            },
          },
          sources: { s1: { start: 0, end: 500 } },
        };
        parts.set(partId, part);

        // Update document parts
        const d = documents.get(part.document_id);
        if (d) {
          const dp = d.parts.find((p) => p.id === partId);
          if (dp) dp.status = "published";
          documents.set(part.document_id, d);
        }

        sendEvent("part_status", { part_id: partId, status: "published" });
        currentPartIndex++;
      }
    } else {
      // All parts done
      const d = documents.get(req.params.id);
      if (d) {
        d.status = "done";
        d.updated_at = new Date().toISOString();
        documents.set(req.params.id, d);
      }
      sendEvent("generation_complete", { document_id: req.params.id });
      clearInterval(interval);
      res.end();
    }
  }, 1500);

  req.on("close", () => clearInterval(interval));
});

// ========== QUIZ ENDPOINTS ==========

app.get("/api/v1/parts/:id/quiz", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const part = parts.get(req.params.id);
  if (!part) {
    return res.status(404).json({
      error_code: "part_not_found",
      detail: "Part not found",
    });
  }

  const quiz = quizzes.get(req.params.id) || [];
  res.json({ quizzes: quiz });
});

app.post("/api/v1/quiz-attempts", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const { part_id, quiz_key, answer } = req.body;
  const quiz = quizzes.get(part_id)?.find((q) => q.key === quiz_key);

  if (!quiz) {
    return res.status(404).json({
      error_code: "quiz_not_found",
      detail: "Quiz not found",
    });
  }

  // Mock grading logic
  let isCorrect = false;
  let correctAnswer = null;
  let explanation = "Это правильный ответ.";
  let optionExplanations = {};

  if (quiz.type === "single_choice") {
    correctAnswer = "a";
    isCorrect = answer === "a";
    optionExplanations = {
      a: "Правильно: признак — это измеримое свойство.",
      b: "Это целевая переменная (target).",
      c: "Это определение модели.",
      d: "Это функция потерь (loss).",
    };
  } else if (quiz.type === "multiple_choice") {
    correctAnswer = ["a", "c"];
    const userAns = Array.isArray(answer) ? answer.sort() : [answer].sort();
    isCorrect =
      JSON.stringify(userAns) === JSON.stringify(correctAnswer.sort());
    optionExplanations = {
      a: "Линейная регрессия — supervised.",
      b: "K-means — unsupervised.",
      c: "Логистическая регрессия — supervised.",
      d: "PCA — unsupervised.",
    };
  } else if (quiz.type === "numeric") {
    correctAnswer = 5;
    isCorrect = Number(answer) === correctAnswer;
    optionExplanations = { 5: "В формуле MSE сумма идет от 1 до m." };
  } else if (quiz.type === "ordering") {
    correctAnswer = ["a", "b", "c", "d"];
    const userAns = Array.isArray(answer) ? answer : [answer];
    isCorrect = JSON.stringify(userAns) === JSON.stringify(correctAnswer);
    optionExplanations = { "a,b,c,d": "Правильный порядок пайплайна." };
  }

  const attemptId = uuidv4();
  quizAttempts.set(attemptId, {
    id: attemptId,
    part_id,
    quiz_key,
    answer,
    is_correct: isCorrect,
    created_at: new Date().toISOString(),
  });

  res.json({
    correct_answer: correctAnswer,
    is_correct: isCorrect,
    explanation,
    option_explanations: optionExplanations,
  });
});

// ========== SHARE ==========

app.post("/api/v1/materials/share", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const { document_id, email } = req.body;
  const doc = documents.get(document_id);

  if (!doc) {
    return res.status(404).json({
      error_code: "document_not_found",
      detail: "Document not found",
    });
  }

  if (doc.role !== "owner") {
    return res.status(403).json({
      error_code: "forbidden",
      detail: "Only owner can share",
    });
  }

  if (email === user.email) {
    return res.status(422).json({
      error_code: "share_self_forbidden",
      detail: "Cannot share with yourself",
    });
  }

  // Mock: just return success
  res.json({ status: "ok" });
});

// ========== WIDGET REPORT ==========

app.post("/api/v1/widgets/:id/reports", (req, res) => {
  const user = requireAuth(req, res);
  if (!user) return;

  const { reason, comment, part_id } = req.body;
  const validReasons = ["wrong", "broken", "ugly", "other"];

  if (!validReasons.includes(reason)) {
    return res.status(422).json({
      error_code: "request_validation_error",
      detail: "Invalid reason",
    });
  }

  // In production, save to database
  console.log("Widget report:", {
    widgetId: req.params.id,
    reason,
    comment,
    partId: part_id,
    userId: user.id,
  });

  res.json({ status: "ok" });
});

// ========== HEALTH ==========

app.get("/health/live", (req, res) => res.json({ status: "ok" }));
app.get("/health/ready", (req, res) => res.json({ status: "ok" }));

// Start server
app.listen(PORT, () => {
  console.log(`🚀 Mock API server running on http://localhost:${PORT}`);
  console.log(`   Proxied by Next.js at /api/*`);
  console.log(`   Demo user: demo@grasp.app / password123`);
});
