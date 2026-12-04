import { z } from "zod";

// The dedicated widget worker runs under a CSP that forbids dynamic evaluation.
z.config({ jitless: true });

export const MAX_PROGRAM_BYTES = 32 * 1024;
export const MAX_MESSAGE_BYTES = 64 * 1024;
export const MAX_TEXT_LENGTH = 256;
const MAX_INPUT_DEPTH = 24;
const MAX_INPUT_VALUES = 4096;
const MAX_FRAMES = 16;
const MAX_NODES = 128;
const MAX_NODE_DEPTH = 5;
const MAX_GRAPH_ITEMS = 128;
const MAX_STATES = 32;
const MAX_ACTIONS_PER_CONTROL = 16;
const MAX_OPTIONS = 8;
const MAX_BINDINGS = 8;
const MAX_COORDINATE = 4096;
const MAX_SCALAR_NUMBER = 1_000_000_000;

const reservedKeys = new Set(["__proto__", "constructor", "prototype"]);
const key = z
  .string()
  .regex(/^[A-Za-z_][A-Za-z0-9_.-]{0,47}$/)
  .refine((value) => !reservedKeys.has(value));
const string = z.string().max(MAX_TEXT_LENGTH);
const label = string.refine((value) => value.trim().length > 0);
const safeNumber = z.number().min(-MAX_SCALAR_NUMBER).max(MAX_SCALAR_NUMBER);
const scalarSchema = z.union([safeNumber, z.boolean(), string]);
export type WidgetScalar = z.infer<typeof scalarSchema>;

const value = z.union([
  scalarSchema,
  z.strictObject({ param: key, fallback: scalarSchema }),
  z.strictObject({ state: key }),
]);
export type ProgramValue = z.infer<typeof value>;

const text = z.union([
  label,
  z.strictObject({
    key,
    fallback: label,
    values: z
      .record(key, value)
      .refine((bindings) => Object.keys(bindings).length <= MAX_BINDINGS)
      .optional(),
  }),
]);
export type ProgramText = z.infer<typeof text>;

const set = z.strictObject({
  type: z.literal("set"),
  state: key,
  value,
});
const add = set.extend({ type: z.literal("add") });
const goTo = z.strictObject({
  type: z.literal("goto"),
  frame: z
    .number()
    .int()
    .min(0)
    .max(MAX_FRAMES - 1),
});
const emit = z.strictObject({ type: z.literal("emit"), name: key, value });
export type ProgramAction =
  | z.infer<typeof set>
  | z.infer<typeof add>
  | z.infer<typeof goTo>
  | z.infer<typeof emit>
  | {
      type: "if";
      left: ProgramValue;
      operator: "eq" | "lt" | "gt";
      right: ProgramValue;
      then: ProgramAction[];
    };
const action: z.ZodType<ProgramAction> = z.lazy(() =>
  z.discriminatedUnion("type", [
    set,
    add,
    goTo,
    emit,
    z.strictObject({
      type: z.literal("if"),
      left: value,
      operator: z.enum(["eq", "lt", "gt"]),
      right: value,
      then: actions,
    }),
  ])
);
const actions = z.array(action).max(MAX_ACTIONS_PER_CONTROL);

const coordinate = z.number().min(-MAX_COORDINATE).max(MAX_COORDINATE);
const size = z.number().positive().max(MAX_COORDINATE);
const position = z.strictObject({ x: coordinate, y: coordinate });
const mark = z.discriminatedUnion("kind", [
  position.extend({ kind: z.literal("point") }),
  z.strictObject({
    kind: z.literal("line"),
    x1: coordinate,
    y1: coordinate,
    x2: coordinate,
    y2: coordinate,
  }),
  z.strictObject({
    kind: z.literal("polyline"),
    points: z.array(position).min(2).max(MAX_GRAPH_ITEMS),
  }),
  position.extend({ kind: z.literal("rect"), width: size, height: size }),
  position.extend({ kind: z.literal("label"), text }),
]);
export type ProgramMark = z.infer<typeof mark>;

const textNode = z.strictObject({
  kind: z.enum(["heading", "text", "caption"]),
  text,
  tone: z.enum(["default", "muted", "accent"]).optional(),
});
const button = z.strictObject({
  kind: z.literal("button"),
  label: text,
  actions,
});
const inputFields = {
  label: text,
  state: key,
  actions: actions.optional(),
};
const toggle = z.strictObject({ kind: z.literal("toggle"), ...inputFields });
const slider = z.strictObject({
  kind: z.literal("slider"),
  ...inputFields,
  min: safeNumber,
  max: safeNumber,
  step: safeNumber.positive(),
});
const choice = z.strictObject({
  kind: z.literal("choice"),
  ...inputFields,
  options: z
    .array(z.strictObject({ value: label, label: text }))
    .min(2)
    .max(MAX_OPTIONS),
});
const scene = z.strictObject({
  kind: z.literal("scene"),
  label: text,
  width: size,
  height: size,
  marks: z.array(mark).max(MAX_GRAPH_ITEMS),
});
const chart = z.strictObject({
  kind: z.literal("chart"),
  label: text,
  axis: text,
  unit: text.optional(),
  display: z.enum(["points", "line", "bars"]),
  values: z
    .array(z.strictObject({ x: z.union([safeNumber, label]), y: value }))
    .min(1)
    .max(MAX_GRAPH_ITEMS),
});

export type ProgramControl =
  | z.infer<typeof button>
  | z.infer<typeof toggle>
  | z.infer<typeof slider>
  | z.infer<typeof choice>;
export type ProgramNode =
  | { kind: "row" | "column"; children: ProgramNode[] }
  | z.infer<typeof textNode>
  | ProgramControl
  | z.infer<typeof scene>
  | z.infer<typeof chart>;
const node: z.ZodType<ProgramNode> = z.lazy(() =>
  z.discriminatedUnion("kind", [
    z.strictObject({
      kind: z.enum(["row", "column"]),
      children: z.array(node).min(1).max(MAX_NODES),
    }),
    textNode,
    button,
    toggle,
    slider,
    choice,
    scene,
    chart,
  ])
);

const programSchema = z.strictObject({
  version: z.literal(2),
  variables: z
    .record(key, scalarSchema)
    .refine((variables) => Object.keys(variables).length <= MAX_STATES)
    .default({}),
  frames: z
    .array(z.strictObject({ nodes: z.array(node).min(1).max(MAX_NODES) }))
    .min(1)
    .max(MAX_FRAMES),
  prediction: z
    .strictObject({
      question: text,
      options: z
        .array(z.strictObject({ label: text, correct: z.boolean() }))
        .min(2)
        .max(MAX_OPTIONS),
      explanation: text,
    })
    .optional(),
  intervalMs: z.number().int().min(250).max(10_000).default(1_000),
});
export type WidgetProgram = z.infer<typeof programSchema>;

function enforceStructure(root: unknown): void {
  const pending = [{ value: root, depth: 0 }];
  let count = 0;
  while (pending.length > 0) {
    const current = pending.pop()!;
    count++;
    if (count > MAX_INPUT_VALUES || current.depth > MAX_INPUT_DEPTH) {
      throw new Error("Widget program exceeds the structural limits");
    }
    if (current.value !== null && typeof current.value === "object") {
      const entries = Object.entries(current.value);
      if (count + pending.length + entries.length > MAX_INPUT_VALUES) {
        throw new Error("Widget program exceeds the structural limits");
      }
      for (const [name, nested] of entries) {
        if (reservedKeys.has(name))
          throw new Error("Invalid widget field name");
        pending.push({ value: nested, depth: current.depth + 1 });
      }
    }
  }
}

function checkReferences(program: WidgetProgram): void {
  let totalNodes = 0;
  let graphItems = 0;
  const stateType = (name: string) => {
    if (!Object.hasOwn(program.variables, name)) {
      throw new Error(`Unknown widget state: ${name}`);
    }
    return typeof program.variables[name];
  };
  const valueType = (source: ProgramValue) => {
    if (typeof source !== "object") return typeof source;
    return "param" in source ? typeof source.fallback : stateType(source.state);
  };
  const checkText = (content: ProgramText) => {
    if (typeof content !== "string") {
      for (const source of Object.values(content.values ?? {}))
        valueType(source);
    }
  };
  const checkActions = (list: readonly ProgramAction[]) => {
    const pending = [...list];
    let count = 0;
    while (pending.length > 0) {
      const action = pending.pop()!;
      if (++count > MAX_ACTIONS_PER_CONTROL) {
        throw new Error("Widget control has too many actions");
      }
      switch (action.type) {
        case "set":
          if (stateType(action.state) !== valueType(action.value)) {
            throw new Error("Widget assignment changes the type of its state");
          }
          break;
        case "add":
          if (
            stateType(action.state) !== "number" ||
            valueType(action.value) !== "number"
          ) {
            throw new Error("Widget arithmetic requires numeric values");
          }
          break;
        case "goto":
          if (action.frame >= program.frames.length) {
            throw new Error("Widget action refers to a nonexistent frame");
          }
          break;
        case "emit":
          valueType(action.value);
          break;
        case "if": {
          const left = valueType(action.left);
          const right = valueType(action.right);
          if (
            left !== right ||
            (action.operator !== "eq" && left !== "number")
          ) {
            throw new Error("Widget comparison operand types are incompatible");
          }
          pending.push(...action.then);
          break;
        }
      }
    }
  };
  function visit(current: ProgramNode, depth: number): void {
    if (++totalNodes > MAX_NODES || depth > MAX_NODE_DEPTH) {
      throw new Error("Widget exceeds the view limits");
    }
    switch (current.kind) {
      case "row":
      case "column":
        current.children.forEach((child) => visit(child, depth + 1));
        break;
      case "heading":
      case "text":
      case "caption":
        checkText(current.text);
        break;
      case "button":
        checkText(current.label);
        checkActions(current.actions);
        break;
      case "toggle":
      case "slider":
      case "choice":
        checkText(current.label);
        checkActions(current.actions ?? []);
        if (
          current.kind === "toggle" &&
          stateType(current.state) !== "boolean"
        ) {
          throw new Error("Widget toggle requires boolean state");
        }
        if (current.kind === "slider") {
          if (
            stateType(current.state) !== "number" ||
            current.min >= current.max ||
            current.step > current.max - current.min ||
            (current.max - current.min) / current.step > 10_000 ||
            !isSliderValue(program.variables[current.state], current)
          ) {
            throw new Error("Invalid widget slider range or state");
          }
        }
        if (current.kind === "choice") {
          const values = current.options.map((option) => option.value);
          if (
            stateType(current.state) !== "string" ||
            new Set(values).size !== values.length ||
            !current.options.some(
              (option) => option.value === program.variables[current.state]
            )
          ) {
            throw new Error("Invalid widget choice options or state");
          }
          current.options.forEach((option) => checkText(option.label));
        }
        break;
      case "scene":
        checkText(current.label);
        for (const mark of current.marks) {
          graphItems += mark.kind === "polyline" ? mark.points.length : 1;
          if (mark.kind === "label") checkText(mark.text);
        }
        break;
      case "chart": {
        checkText(current.label);
        checkText(current.axis);
        if (current.unit !== undefined) checkText(current.unit);
        const xType = typeof current.values[0].x;
        for (const point of current.values) {
          graphItems++;
          if (typeof point.x !== xType || valueType(point.y) !== "number") {
            throw new Error(
              "Widget chart requires a consistent axis and numeric values"
            );
          }
        }
        break;
      }
    }
    if (graphItems > MAX_GRAPH_ITEMS)
      throw new Error("Widget graph exceeds its item limit");
  }

  for (const frame of program.frames)
    frame.nodes.forEach((current) => visit(current, 1));
  if (program.prediction) {
    checkText(program.prediction.question);
    checkText(program.prediction.explanation);
    program.prediction.options.forEach((option) => checkText(option.label));
    if (
      program.prediction.options.filter((option) => option.correct).length !== 1
    ) {
      throw new Error("Widget prediction must have exactly one correct option");
    }
  }
}

export function isSliderValue(
  value: unknown,
  range: { min: number; max: number; step: number }
): value is number {
  if (
    typeof value !== "number" ||
    !Number.isFinite(value) ||
    value < range.min ||
    value > range.max
  )
    return false;
  const offset = (value - range.min) / range.step;
  return Math.abs(offset - Math.round(offset)) <= 1e-7;
}

export function parseProgram(raw: string): WidgetProgram {
  if (
    typeof raw !== "string" ||
    raw.length > MAX_PROGRAM_BYTES ||
    new TextEncoder().encode(raw).byteLength > MAX_PROGRAM_BYTES
  ) {
    throw new Error("Widget program exceeds the byte limit");
  }
  let document: unknown;
  try {
    document = JSON.parse(raw);
  } catch {
    throw new Error("Widget program is invalid JSON");
  }
  enforceStructure(document);
  const result = programSchema.safeParse(document);
  if (!result.success) {
    const path = result.error.issues[0]?.path.join(".");
    throw new Error(
      path ? `Invalid widget program field: ${path}` : "Invalid widget program"
    );
  }
  checkReferences(result.data);
  return result.data;
}

export function isScalar(value: unknown): value is WidgetScalar {
  return (
    typeof value === "boolean" ||
    (typeof value === "string" && value.length <= MAX_TEXT_LENGTH) ||
    (typeof value === "number" &&
      Number.isFinite(value) &&
      Math.abs(value) <= MAX_SCALAR_NUMBER)
  );
}
