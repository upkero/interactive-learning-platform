import type { Meta, StoryObj } from "@storybook/react";
import { PrimitiveStory } from "../../../.storybook/PrimitiveStory";
import { treeOps } from "./index";
const meta = {
  title: "Primitives/tree-ops",
  component: PrimitiveStory,
  args: { definition: treeOps, example: treeOps.examples[0].name },
  argTypes: {
    definition: { control: false },
    example: {
      control: "select",
      options: treeOps.examples.map((e) => e.name),
    },
    mode: { control: "inline-radio", options: treeOps.modes },
    locale: { control: false },
    params: { control: "object" },
  },
} satisfies Meta<typeof PrimitiveStory>;
export default meta;
type Story = StoryObj<typeof meta>;
export const BstDelete: Story = { args: { example: "bst-delete" } };
export const AvlRotation: Story = { args: { example: "avl-rotation" } };
export const MinHeap: Story = { args: { example: "min-heap" } };
export const BtreeSplit: Story = { args: { example: "btree-split" } };
