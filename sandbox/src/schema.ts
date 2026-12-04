export type RunRequest = {
  param_sets: Record<string, unknown>[];
  mode: 'watch' | 'steps' | 'predict';
  labels: Record<string, string>;
  locale: string;
  viewport: { w: number; h: number };
} & ({ source_tsx: string; widget_program?: never } | { widget_program: Record<string, unknown>; source_tsx?: never });

export type RunResponse = {
  ok: boolean;
  compiled_js: string | null;
  widget_program?: Record<string, unknown>;
  console_errors: string[];
  screenshots: string[];
  timings: { render_ms?: number[]; total_ms?: number };
};

export const runRequestSchema = {
  type: 'object',
  required: ['param_sets', 'mode', 'labels', 'locale'],
  oneOf: [{ required: ['source_tsx'] }, { required: ['widget_program'] }],
  additionalProperties: false,
  properties: {
    source_tsx: { type: 'string', minLength: 1, maxLength: 500_000 },
    widget_program: { type: 'object', additionalProperties: true },
    param_sets: {
      type: 'array', minItems: 1, maxItems: 3,
      items: { type: 'object', additionalProperties: true },
    },
    mode: { type: 'string', enum: ['watch', 'steps', 'predict'] },
    labels: { type: 'object', additionalProperties: { type: 'string' } },
    locale: { type: 'string', minLength: 2, maxLength: 35 },
    viewport: {
      type: 'object', required: ['w', 'h'], additionalProperties: false,
      properties: {
        w: { type: 'integer', minimum: 1, maximum: 1920 },
        h: { type: 'integer', minimum: 1, maximum: 1080 },
      },
      default: { w: 800, h: 500 },
    },
  },
} as const;
