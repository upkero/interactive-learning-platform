export const runtime = "nodejs";
export const dynamic = "force-dynamic";

// The upstream sends an SSE heartbeat every 15 seconds, including while idle.
const upstreamTimeout = 30_000;

export async function GET(request: Request) {
  const requestUrl = new URL(request.url);
  const documentId = requestUrl.searchParams.get("document");
  if (
    !documentId ||
    !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(documentId)
  ) {
    return new Response(null, { status: 400 });
  }

  const upstreamUrl = new URL(
    `/api/v1/documents/${documentId}/events`,
    process.env.API_INTERNAL_URL ?? "http://localhost:8000"
  );
  const cursor = requestUrl.searchParams.get("last_event_id");
  if (cursor) upstreamUrl.searchParams.set("last_event_id", cursor);
  const headers = new Headers({ Accept: "text/event-stream" });
  for (const name of ["Cookie", "Last-Event-ID", "Accept-Language"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const upstreamConnection = new AbortController();
  const signal = AbortSignal.any([request.signal, upstreamConnection.signal]);
  const startTimeout = () =>
    setTimeout(() => {
      upstreamConnection.abort();
    }, upstreamTimeout);
  let timeout = startTimeout();
  let upstream: Response;
  try {
    upstream = await fetch(upstreamUrl, {
      headers,
      signal,
      cache: "no-store",
      redirect: "error",
    });
  } catch {
    return new Response(null, { status: 502 });
  } finally {
    clearTimeout(timeout);
  }

  if (
    !upstream.ok ||
    !upstream.body ||
    !upstream.headers.get("content-type")?.startsWith("text/event-stream")
  ) {
    await upstream.body?.cancel();
    return new Response(null, { status: upstream.ok ? 502 : upstream.status });
  }

  const reader = upstream.body.getReader();
  let cancelled = false;
  const stream = new ReadableStream<Uint8Array>({
    async pull(controller) {
      timeout = startTimeout();
      try {
        const { done, value } = await reader.read();
        if (done) controller.close();
        else controller.enqueue(value);
      } catch {
        // Even after headers were sent, send EOF so EventSource can reconnect.
        if (!cancelled && !request.signal.aborted) controller.close();
      } finally {
        clearTimeout(timeout);
      }
    },
    cancel() {
      cancelled = true;
      clearTimeout(timeout);
      upstreamConnection.abort();
    },
  });
  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
