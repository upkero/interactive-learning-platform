import type { Meta, StoryObj } from "@storybook/react";
import { PrimitiveStory } from "../../../.storybook/PrimitiveStory";
import { arrayOps } from "./index";
const meta = {
  title: "Primitives/array-ops",
  component: PrimitiveStory,
  args: { definition: arrayOps, example: arrayOps.examples[0].name },
  argTypes: {
    definition: { control: false },
    example: {
      control: "select",
      options: arrayOps.examples.map((e) => e.name),
    },
    mode: { control: "inline-radio", options: arrayOps.modes },
    locale: { control: false },
    params: { control: "object" },
  },
} satisfies Meta<typeof PrimitiveStory>;
export default meta;
type Story = StoryObj<typeof meta>;
export const BubbleSort: Story = { args: { example: "bubble-sort" } };
export const InsertionSort: Story = { args: { example: "insertion-sort" } };
export const SelectionSort: Story = { args: { example: "selection-sort" } };
export const BinarySearch: Story = { args: { example: "binary-search" } };

export const Maximum: Story = {
  args: {
    mode: "steps",
    params: {
      operation: "bubble",
      values: Array.from({ length: 12 }, (_, i) => 12 - i),
    },
  },
};

export const MaximumBinarySearch: Story = {
  args: {
    mode: "steps",
    params: {
      operation: "binary-search",
      values: Array.from({ length: 16 }, (_, i) => 16 - i),
      target: 17,
    },
  },
};
