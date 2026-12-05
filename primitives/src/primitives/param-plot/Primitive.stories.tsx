import type { Meta, StoryObj } from "@storybook/react";
import { PrimitiveStory } from "../../../.storybook/PrimitiveStory";
import { paramPlot } from "./index";
import { boundaryLabels } from "./label-fixtures";
const meta = {
  title: "Primitives/param-plot",
  component: PrimitiveStory,
  args: { definition: paramPlot, example: paramPlot.examples[0].name },
  argTypes: {
    definition: { control: false },
    example: {
      control: "select",
      options: paramPlot.examples.map((e) => e.name),
    },
    mode: { control: "inline-radio", options: paramPlot.modes },
    locale: { control: false },
    params: { control: "object" },
  },
} satisfies Meta<typeof PrimitiveStory>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Complexity: Story = { args: { example: "complexity" } };
export const CacheHitRate: Story = { args: { example: "cache-hit-rate" } };
export const LongLabels: Story = {
  args: { mode: "watch", params: boundaryLabels() },
};
export const LongUnicodeLabels: Story = {
  args: { mode: "watch", params: boundaryLabels(true) },
};
function labeledPoints(secondX: number): Story {
  return {
    args: {
      mode: "watch",
      params: {
        xMin: 1,
        xMax: 20,
        curves: [{ id: "line", label: "Line", function: "linear" }],
        points: [
          { x: 10, label: "Alpha" },
          { x: secondX, label: "Beta" },
        ],
      },
    },
  };
}

export const CoincidentPoints: Story = labeledPoints(10);
export const NearbyPoints: Story = labeledPoints(10.001);
export const OverlappingPointLabels: Story = labeledPoints(11.3);
export const CrossoverPrecision: Story = {
  args: {
    mode: "predict",
    params: {
      xMin: 1.975,
      xMax: 2.075,
      samples: 10,
      predictQuestions: 10,
      curves: [
        { id: "line", label: "1.977 n", function: "linear", factor: 1.977 },
        { id: "square", label: "n²", function: "quadratic" },
      ],
    },
  },
};

export const NarrowDomain: Story = {
  args: {
    mode: "watch",
    params: {
      xMin: 2.001,
      xMax: 2.009,
      scale: "linear",
      curves: [{ id: "line", label: "n", function: "linear" }],
    },
  },
};
export const AdjacentLogEndpoints: Story = {
  args: {
    mode: "watch",
    params: {
      xMin: 10,
      xMax: 10.000000000000002,
      scale: "log",
      curves: [{ id: "line", label: "n", function: "linear" }],
    },
  },
};
