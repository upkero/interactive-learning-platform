import type { Meta, StoryObj } from "@storybook/react";
import { PrimitiveStory } from "../../../.storybook/PrimitiveStory";
import { laneTimeline } from "./index";
const meta = {
  title: "Primitives/lane-timeline",
  component: PrimitiveStory,
  args: { definition: laneTimeline, example: laneTimeline.examples[0].name },
  argTypes: {
    definition: { control: false },
    example: {
      control: "select",
      options: laneTimeline.examples.map((e) => e.name),
    },
    mode: { control: "inline-radio", options: laneTimeline.modes },
    locale: { control: false },
    params: { control: "object" },
  },
} satisfies Meta<typeof PrimitiveStory>;
export default meta;
type Story = StoryObj<typeof meta>;
export const Fcfs: Story = { args: { example: "fcfs" } };
export const Sjf: Story = { args: { example: "sjf" } };
export const RoundRobin: Story = { args: { example: "round-robin" } };
export const Transactions: Story = { args: { example: "transactions" } };

const longLane = "W".repeat(32);
export const LongLabels: Story = {
  args: {
    mode: "steps",
    params: {
      variant: "explicit",
      lanes: [longLane, "Second lane"],
      intervals: [{ lane: longLane, start: 0, end: 4, kind: "run" }],
    },
  },
};
