export async function GET(request: Request) {
  const { pathname, search } = new URL(request.url);
  const target = new URL(
    process.env.API_INTERNAL_URL ?? "http://localhost:8000"
  );
  target.pathname = pathname;
  target.search = search;
  const headers = new Headers({ Accept: "text/event-stream" });
  for (const name of ["Cookie", "Last-Event-ID", "Accept-Language"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      headers,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal,
    });
  } catch {
    return new Response(null, { status: 502 });
  }

  const responseHeaders = {
    "Content-Type": upstream.headers.get("Content-Type") ?? "text/event-stream",
    "Cache-Control": "no-store, no-transform",
    "X-Accel-Buffering": "no",
  };
  if (!upstream.ok || !upstream.body) {
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  }

  const reader = upstream.body.getReader();
  let cancelled = false;
  const stream = new ReadableStream<Uint8Array>({
    async pull(controller) {
      try {
        const { done, value } = await reader.read();
        if (!done) {
          controller.enqueue(value);
          return;
        }
      } catch {
        // Next's external rewrite can leave the downstream socket open on
        // an upstream reset. Close it explicitly so EventSource can retry.
      }
      if (!cancelled) controller.close();
    },
    async cancel() {
      cancelled = true;
      await reader.cancel().catch(() => undefined);
    },
  });
  return new Response(stream, {
    status: upstream.status,
    headers: responseHeaders,
  });
}
