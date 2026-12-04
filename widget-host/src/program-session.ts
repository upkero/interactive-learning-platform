import type { ProgramRequest, ProgramResult } from "./program.worker";

const JOB_LIMIT = 8;
const JOB_TIMEOUT_MS = 4_500;

type ProgramWorker = Pick<Worker, "addEventListener" | "postMessage" | "terminate">;
type Job = { request: ProgramRequest; id: number; deadline: number };
type Success = Extract<ProgramResult, { model: unknown }>;

export class ProgramSession {
  private queue: Job[] = [];
  private nextId = 0;
  private timer: ReturnType<typeof setTimeout> | undefined;
  private stopped = false;

  constructor(
    private readonly worker: ProgramWorker,
    private readonly render: (result: Success) => void,
    private readonly reportError: (message: string) => void,
    private readonly releaseScript: () => void,
  ) {
    worker.addEventListener("message", releaseScript, { once: true });
    worker.addEventListener("message", (event: MessageEvent<ProgramResult>) => this.receive(event.data));
    worker.addEventListener("error", () => this.fail("Widget execution failed"));
    worker.addEventListener("messageerror", () => this.fail("Invalid widget worker response"));
  }

  send(request: ProgramRequest): void {
    if (this.stopped) return;
    if (this.queue.length >= JOB_LIMIT) {
      this.fail("Widget execution queue is full");
      return;
    }
    const job = { request, id: ++this.nextId, deadline: performance.now() + JOB_TIMEOUT_MS };
    this.queue.push(job);
    if (this.queue.length === 1) this.start(job);
  }

  stop(): void {
    if (this.stopped) return;
    this.stopped = true;
    clearTimeout(this.timer);
    this.queue = [];
    this.worker.terminate();
    this.releaseScript();
  }

  private fail(message: string): void {
    if (this.stopped) return;
    this.stop();
    this.reportError(message);
  }

  private start(job: Job): void {
    const remaining = job.deadline - performance.now();
    if (remaining <= 0) {
      this.fail("Widget execution timeout");
      return;
    }
    this.timer = setTimeout(() => this.fail("Widget execution timeout"), remaining);
    try {
      this.worker.postMessage({ ...job.request, id: job.id });
    } catch {
      this.fail("Widget inputs could not be sent");
    }
  }

  private receive(result: ProgramResult): void {
    const active = this.queue[0];
    if (!active || result.id !== active.id) return;
    if (performance.now() >= active.deadline) {
      this.fail("Widget execution timeout");
      return;
    }
    if ("error" in result) {
      this.fail(result.error);
      return;
    }
    clearTimeout(this.timer);
    try {
      this.render(result);
    } catch {
      this.fail("Widget rendering failed");
      return;
    }
    this.queue.shift();
    const next = this.queue[0];
    if (next) this.start(next);
  }
}
