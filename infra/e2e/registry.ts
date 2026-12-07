import { createElement } from "react";
import type { AnyPrimitiveDefinition } from "./core/types";
import { threeFrame } from "./test/fixtures/three-frame/definition";
import { threeFrameLabels } from "./test/fixtures/three-frame/labels";

const ThreeFrame = threeFrame.component;

export const primitiveRegistry: readonly AnyPrimitiveDefinition[] = [
  {
    ...threeFrame,
    component: ({ labels, ...props }) => {
      const locale = labels["common.next"] === "Далее" ? "ru" : "en";
      return createElement(ThreeFrame, {
        ...props,
        labels: { ...labels, ...threeFrameLabels[locale] },
      });
    },
  },
];

export function getPrimitive(id: string): AnyPrimitiveDefinition | undefined {
  return primitiveRegistry.find((primitive) => primitive.id === id);
}

export function getPrimitives(): readonly AnyPrimitiveDefinition[] {
  return primitiveRegistry;
}
