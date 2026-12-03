import type { Frame } from "../../core/types";
import { ask, binary, finish } from "../shared/model";
import { paramsSchema, type Params } from "./schema";
export interface ArrayFrame extends Frame {
  cells: { id: string; value: number }[];
  active: number[];
  range?: [number, number];
  found?: number;
  done: boolean;
  target?: number;
}
export function buildFrames(input: Params): ArrayFrame[] {
  const p = paramsSchema.parse(input);
  return buildValidatedFrames(p);
}

export function buildValidatedFrames(p: Params): ArrayFrame[] {
  const cells = p.values.map((value, i) => ({ id: `cell-${i}`, value }));
  const frames: ArrayFrame[] = [];
  function emit(
    action: string,
    active: number[] = [],
    extra: Partial<ArrayFrame> = {}
  ) {
    frames.push({
      cells: cells.map((c) => ({ ...c })),
      active,
      done: false,
      target: p.operation === "binary-search" ? p.target : undefined,
      captionKey: `array-ops.${action}`,
      ...extra,
    });
  }
  emit("initial");
  if (p.operation === "binary-search") {
    cells.sort((a, b) => a.value - b.value);
    emit("sorted-copy");
    let left = 0,
      right = cells.length - 1;
    while (left <= right) {
      const mid = Math.floor((left + right) / 2);
      const direction =
        cells[mid].value === p.target
          ? "found"
          : cells[mid].value < p.target
            ? "right"
            : "left";
      emit("compare", [mid], {
        range: [left, right],
        question: {
          ...ask(
            `search-${frames.length}`,
            "array-ops.searchQuestion",
            ["left", "right", "found"],
            direction
          ),
          options: ["left", "right", "found-option"].map((v, i) => ({
            id: String(i),
            labelKey: `array-ops.${v}`,
          })),
        },
      });
      if (direction === "found") {
        emit("found", [mid], { found: mid, done: true });
        return finish(frames, p.predictQuestions);
      }
      if (direction === "right") left = mid + 1;
      else right = mid - 1;
    }
    emit("not-found", [], { done: true });
  } else {
    const compare = (i: number, j: number, swap: boolean) =>
      emit("compare", [i, j], {
        question: binary(
          `compare-${frames.length}`,
          "array-ops.swapQuestion",
          swap
        ),
      });
    const swap = (i: number, j: number) => {
      [cells[i], cells[j]] = [cells[j], cells[i]];
      emit("swap", [i, j]);
    };
    if (p.operation === "bubble") {
      for (let end = cells.length - 1; end > 0; end--) {
        let changed = false;
        for (let i = 0; i < end; i++) {
          const yes = cells[i].value > cells[i + 1].value;
          compare(i, i + 1, yes);
          if (yes) {
            swap(i, i + 1);
            changed = true;
          }
        }
        if (!changed) break;
      }
    } else if (p.operation === "insertion") {
      for (let i = 1; i < cells.length; i++)
        for (let j = i; j > 0; j--) {
          const yes = cells[j - 1].value > cells[j].value;
          compare(j - 1, j, yes);
          if (!yes) break;
          swap(j - 1, j);
        }
    } else {
      for (let i = 0; i < cells.length - 1; i++) {
        let min = i;
        for (let j = i + 1; j < cells.length; j++) {
          emit("minimum", [min, j], {
            question: binary(
              `minimum-${frames.length}`,
              "array-ops.minimumQuestion",
              cells[j].value < cells[min].value
            ),
          });
          if (cells[j].value < cells[min].value) min = j;
        }
        if (min !== i) swap(min, i);
      }
    }
    emit("sorted", [], { done: true });
  }
  return finish(frames, p.predictQuestions);
}
