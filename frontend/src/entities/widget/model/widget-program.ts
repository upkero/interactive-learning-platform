export const WIDGET_PROGRAM_PREFIX = "grasp-widget-v1\n";
const MAX_PROGRAM_LENGTH = 16_384;
const MAX_SCREENS = 16;
const MAX_TEXT_ITEMS = 8;
const MAX_ACTIONS = 6;
const MAX_LABEL_LENGTH = 256;

export interface WidgetScreen {
  text: string[];
  actions: { label: string; to: number }[];
}

export interface WidgetScreenRequest {
  program: string;
  screen: number;
}

export function isWidgetProgram(program: string): boolean {
  return (
    program.length <= MAX_PROGRAM_LENGTH &&
    program.startsWith(WIDGET_PROGRAM_PREFIX)
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isLabel(value: unknown): value is string {
  return (
    typeof value === "string" &&
    value.length <= MAX_LABEL_LENGTH &&
    value.trim().length > 0
  );
}

function isIndex(value: unknown, length: number): value is number {
  return (
    typeof value === "number" &&
    Number.isInteger(value) &&
    value >= 0 &&
    value < length
  );
}

function isScreen(value: unknown, screens: number): value is WidgetScreen {
  if (!isRecord(value)) return false;
  const { text, actions } = value;
  return (
    Array.isArray(text) &&
    text.length <= MAX_TEXT_ITEMS &&
    text.every(isLabel) &&
    Array.isArray(actions) &&
    actions.length <= MAX_ACTIONS &&
    actions.every(
      (action: unknown) =>
        isRecord(action) && isLabel(action.label) && isIndex(action.to, screens)
    )
  );
}

export function readWidgetScreen(
  request: WidgetScreenRequest
): WidgetScreen | null {
  if (!isWidgetProgram(request.program)) return null;

  let program: unknown;
  try {
    program = JSON.parse(request.program.slice(WIDGET_PROGRAM_PREFIX.length));
  } catch {
    return null;
  }

  if (!isRecord(program)) return null;
  const { screens } = program;
  if (
    !Array.isArray(screens) ||
    screens.length > MAX_SCREENS ||
    !isIndex(request.screen, screens.length) ||
    !screens.every((screen: unknown) => isScreen(screen, screens.length))
  ) {
    return null;
  }
  const screen = screens[request.screen];
  return {
    text: screen.text.slice(),
    actions: screen.actions.map(({ label, to }) => ({ label, to })),
  };
}
