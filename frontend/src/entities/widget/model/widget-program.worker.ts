import { readWidgetScreen, type WidgetScreenRequest } from "./widget-program";

self.onmessage = (event: MessageEvent<WidgetScreenRequest>) => {
  self.postMessage(readWidgetScreen(event.data));
};
