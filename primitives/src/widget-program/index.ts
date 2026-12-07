export { MAX_MESSAGE_BYTES } from "./schema";
import {
  isScalar,
  isSliderValue,
  MAX_TEXT_LENGTH,
  parseProgram,
  type ProgramAction,
  type ProgramNode,
  type ProgramValue,
  type ProgramText,
  type WidgetScalar,
} from "./schema";

export type WidgetEvent = { name: string; value: WidgetScalar };
export type WidgetCommand =
  | {
      type: "control";
      frameRevision: number;
      path: number[];
      value?: WidgetScalar;
    }
  | { type: "step"; frameRevision: number; direction: -1 | 1 }
  | { type: "predict"; option: number };
type Inputs = {
  params: unknown;
  labels: Record<string, string>;
  mode: "watch" | "steps" | "predict";
  locale: string;
};

function field(object: unknown, key: string): unknown {
  return object !== null &&
    typeof object === "object" &&
    Object.hasOwn(object, key)
    ? (object as Record<string, unknown>)[key]
    : undefined;
}

export function createWidgetProgram(raw: string) {
  const program = parseProgram(raw);
  const state = new Map(Object.entries(program.variables));
  let frame = 0;
  let frameRevision = 0;
  function goTo(next: number) {
    if (frame === next) return;
    frame = next;
    frameRevision += 1;
  }
  let answer: number | undefined;
  let inputs: Inputs;

  function value(binding: ProgramValue): WidgetScalar {
    if (typeof binding !== "object") return binding;
    if ("state" in binding) return state.get(binding.state)!;
    const candidate = field(inputs.params, binding.param);
    return isScalar(candidate) && typeof candidate === typeof binding.fallback
      ? candidate
      : binding.fallback;
  }

  function text(label: ProgramText): string {
    if (typeof label === "string") return label;
    const translation = field(inputs.labels, label.key);
    const template =
      typeof translation === "string" && translation.length <= MAX_TEXT_LENGTH
        ? translation
        : label.fallback;
    return template
      .replace(/\{([A-Za-z_][A-Za-z0-9_.-]{0,47})\}/g, (match, key: string) => {
        const binding = field(label.values, key);
        return binding === undefined
          ? match
          : String(value(binding as ProgramValue));
      })
      .slice(0, MAX_TEXT_LENGTH);
  }

  function resolve(node: ProgramNode): WidgetViewNode {
    switch (node.kind) {
      case "row":
      case "column":
        return { kind: node.kind, children: node.children.map(resolve) };
      case "heading":
      case "text":
      case "caption":
        return { kind: node.kind, text: text(node.text), tone: node.tone };
      case "button":
        return { kind: node.kind, label: text(node.label) };
      case "toggle":
        return {
          kind: node.kind,
          label: text(node.label),
          value: state.get(node.state) === true,
        };
      case "slider":
        return {
          kind: node.kind,
          label: text(node.label),
          min: node.min,
          max: node.max,
          step: node.step,
          value: Number(state.get(node.state)),
        };
      case "choice":
        return {
          kind: node.kind,
          label: text(node.label),
          value: String(state.get(node.state)),
          options: node.options.map((option) => ({
            value: option.value,
            label: text(option.label),
          })),
        };
      case "scene":
        return {
          kind: node.kind,
          label: text(node.label),
          width: node.width,
          height: node.height,
          marks: node.marks.map((mark) =>
            mark.kind === "label" ? { ...mark, text: text(mark.text) } : mark
          ),
        };
      case "chart":
        return {
          kind: node.kind,
          label: text(node.label),
          axis: text(node.axis),
          unit: node.unit === undefined ? undefined : text(node.unit),
          display: node.display,
          values: node.values.map((point) => ({
            x: point.x,
            y: Number(value(point.y)),
          })),
        };
    }
  }

  function model() {
    const prediction =
      inputs.mode === "predict" ? program.prediction : undefined;
    return {
      frame,
      frameRevision,
      count: program.frames.length,
      mode: inputs.mode,
      locale: inputs.locale,
      intervalMs: program.intervalMs,
      nodes: program.frames[frame].nodes.map(resolve),
      prediction: prediction && {
        question: text(prediction.question),
        options: prediction.options.map((option) => text(option.label)),
        answer,
        feedback:
          answer === undefined
            ? undefined
            : {
                correct: prediction.options[answer].correct,
                explanation: text(prediction.explanation),
              },
      },
    };
  }

  function execute(actions: ProgramAction[], events: WidgetEvent[]): void {
    for (const action of actions) {
      switch (action.type) {
        case "set":
          state.set(action.state, value(action.value));
          break;
        case "add": {
          const result =
            Number(state.get(action.state)) + Number(value(action.value));
          if (!isScalar(result))
            throw new Error("Widget arithmetic exceeds the scalar limit");
          state.set(action.state, result);
          break;
        }
        case "goto":
          goTo(action.frame);
          break;
        case "emit":
          events.push({ name: action.name, value: value(action.value) });
          break;
        case "if": {
          const left = value(action.left);
          const right = value(action.right);
          const matches =
            action.operator === "eq"
              ? left === right
              : action.operator === "lt"
                ? Number(left) < Number(right)
                : Number(left) > Number(right);
          if (matches) execute(action.then, events);
          break;
        }
      }
    }
  }

  return {
    update(next: Inputs) {
      inputs = next;
      return model();
    },
    dispatch(command: WidgetCommand) {
      const events: WidgetEvent[] = [];
      if (
        command.type !== "predict" &&
        command.frameRevision !== frameRevision
      ) {
        return { model: model(), events };
      }
      if (command.type === "step") {
        goTo(
          Math.min(
            program.frames.length - 1,
            Math.max(0, frame + command.direction)
          )
        );
      } else if (command.type === "predict") {
        if (
          inputs.mode === "predict" &&
          answer === undefined &&
          program.prediction?.options[command.option]
        ) {
          answer = command.option;
        }
      } else {
        let nodes = program.frames[frame].nodes;
        let node: ProgramNode | undefined;
        for (const index of command.path) {
          node = nodes[index];
          nodes =
            node?.kind === "row" || node?.kind === "column"
              ? node.children
              : [];
        }
        if (node?.kind === "button") {
          execute(node.actions, events);
        } else if (
          (node?.kind === "toggle" && typeof command.value === "boolean") ||
          (node?.kind === "slider" && isSliderValue(command.value, node)) ||
          (node?.kind === "choice" &&
            node.options.some((option) => option.value === command.value))
        ) {
          state.set(node.state, command.value!);
          execute(node.actions ?? [], events);
        }
      }
      return { model: model(), events };
    },
  };
}

type ViewMark =
  | Exclude<import("./schema").ProgramMark, { kind: "label" }>
  | { kind: "label"; x: number; y: number; text: string };
export type WidgetViewNode =
  | { kind: "row" | "column"; children: WidgetViewNode[] }
  | {
      kind: "heading" | "text" | "caption";
      text: string;
      tone?: "default" | "muted" | "accent";
    }
  | { kind: "button"; label: string }
  | { kind: "toggle"; label: string; value: boolean }
  | {
      kind: "slider";
      label: string;
      value: number;
      min: number;
      max: number;
      step: number;
    }
  | {
      kind: "choice";
      label: string;
      value: string;
      options: { value: string; label: string }[];
    }
  | {
      kind: "scene";
      label: string;
      width: number;
      height: number;
      marks: ViewMark[];
    }
  | {
      kind: "chart";
      label: string;
      axis: string;
      unit?: string;
      display: "points" | "line" | "bars";
      values: { x: number | string; y: number }[];
    };
export type WidgetProgramEngine = ReturnType<typeof createWidgetProgram>;
export type WidgetFrameModel = ReturnType<WidgetProgramEngine["update"]>;
