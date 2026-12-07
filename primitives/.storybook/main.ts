import { mergeConfig } from "vite";
import type { StorybookConfig } from "@storybook/react-vite";
const config: StorybookConfig = {
  stories: ["../src/**/*.stories.@(ts|tsx)"],
  addons: [
    "@storybook/addon-controls",
    "@storybook/addon-actions",
    "@storybook/addon-toolbars",
    "@storybook/addon-a11y",
  ],
  framework: "@storybook/react-vite",
  // Profiling build is confined to the development showcase, never consumers.
  viteFinal: (config) =>
    mergeConfig(config, {
      resolve: { alias: { "react-dom/client": "react-dom/profiling" } },
    }),
};
export default config;
