import { useState } from "react";
import { createRoot } from "react-dom/client";
import { isFinalEvent, parseSseEvent } from "@/entities/document/model/events";
import { useEventStream } from "@/shared/lib/sse/useEventStream";

function StreamProbe() {
  const [events, setEvents] = useState<string[]>([]);
  const { status, lastEventId } = useEventStream({
    url: "/api/v1/documents/test/events",
    parse: parseSseEvent,
    isFinal: isFinalEvent,
    onEvent: ({ event, id }) =>
      setEvents((previous) => [...previous, `${event}:${id}`]),
  });

  return (
    <>
      <output id="status">{status}</output>
      <output id="cursor">{lastEventId}</output>
      <output id="events">{JSON.stringify(events)}</output>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StreamProbe />);
