import { boundaryLabels } from "./label-fixtures";
import type { Meta, StoryObj } from "@storybook/react";
import { PrimitiveStory } from "../../../.storybook/PrimitiveStory";
import { graphMessages } from "./index";
const meta = {
  title: "Primitives/graph-messages",
  component: PrimitiveStory,
  args: { definition: graphMessages, example: graphMessages.examples[0].name },
  argTypes: {
    definition: { control: false },
    example: {
      control: "select",
      options: graphMessages.examples.map((e) => e.name),
    },
    mode: { control: "inline-radio", options: graphMessages.modes },
    locale: { control: false },
    params: { control: "object" },
  },
} satisfies Meta<typeof PrimitiveStory>;
export default meta;
type Story = StoryObj<typeof meta>;
export const TcpHandshake: Story = { args: { example: "tcp-handshake" } };
export const LostRetry: Story = { args: { example: "lost-retry" } };
export const ThreeRouters: Story = { args: { example: "three-routers" } };

export const Maximum: Story = {
  args: {
    mode: "steps",
    params: {
      nodes: Array.from({ length: 8 }, (_, i) => ({
        id: String(i),
        label: `Router ${i}`,
      })),
      edges: Array.from({ length: 8 }, (_, from) =>
        Array.from({ length: 7 - from }, (_, offset) => ({
          from: String(from),
          to: String(from + offset + 1),
        }))
      ).flat(),
      messages: Array.from({ length: 20 }, (_, i) => ({
        from: String(i % 7),
        to: String((i % 7) + 1),
        label: `DATA ${i}`,
      })),
    },
  },
};

export const LongLabelsTwoNodes: Story = {
  args: { mode: "steps", params: boundaryLabels(2) },
};
export const LongLabelsEightNodes: Story = {
  args: { mode: "steps", params: boundaryLabels(8) },
};
export const LongUnicodeLabels: Story = {
  args: { mode: "steps", params: boundaryLabels(8, true) },
};
