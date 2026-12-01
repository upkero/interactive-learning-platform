import type { Meta, StoryObj } from "@storybook/react";
import { PrimitiveStory } from "../../../.storybook/PrimitiveStory";
import { stateMachine } from "./index";
const meta = {
  title: "Primitives/state-machine",
  component: PrimitiveStory,
  args: { definition: stateMachine, example: stateMachine.examples[0].name },
  argTypes: {
    definition: { control: false },
    example: {
      control: "select",
      options: stateMachine.examples.map((e) => e.name),
    },
    mode: { control: "inline-radio", options: stateMachine.modes },
    locale: { control: false },
    params: { control: "object" },
  },
} satisfies Meta<typeof PrimitiveStory>;
export default meta;
type Story = StoryObj<typeof meta>;
export const TcpLifecycle: Story = { args: { example: "tcp-lifecycle" } };
export const ProcessStates: Story = { args: { example: "process-states" } };
export const InvalidEvent: Story = { args: { example: "invalid-event" } };
