import { isLocal, localRequest } from "@/server/local";
import { guard } from "@/server/auth";
import { markPostgresPushed } from "@/server/postgres-state";
import { isDemo, isPostgres } from "@/server/env";
import { redis } from "@/server/redis";
import { listEvents, preferences } from "@/server/repository";
import { alertChannels } from "@/core/alerts";
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(request: Request) {
  const rejected = guard(request);
  if (rejected) return rejected;
  const encoder = new TextEncoder();
  let cleanup: () => void = () => undefined;
  const body = new ReadableStream({
    async start(controller) {
      let closed = false,
        busy = false,
        initialized = false;
      const known = new Map<string, string>();
      let subscriber: ReturnType<typeof redis> | undefined;
      const send = (name: string, value: unknown) => {
        if (!closed) controller.enqueue(encoder.encode(`event: ${name}\ndata: ${JSON.stringify(value)}\n\n`));
      };
      // Periodic reconciliation recovers events missed during a Redis pub/sub disconnect.
      const refresh = async () => {
        if (busy || closed) return;
        busy = true;
        try {
          const events = await listEvents(),
            prefs = await preferences();
          const changed = events.filter((e) => known.get(e.id) !== e.updatedAt);
          const alerts = initialized
            ? changed
                .filter(
                  (e) =>
                    alertChannels(e, prefs).includes("browser") &&
                    e.items.some((i) => Date.now() - Date.parse(i.publishedAt) < 5 * 60 * 1000),
                )
                .map((e) => e.id)
            : [];
          for (const e of events) known.set(e.id, e.updatedAt);
          for (const id of known.keys()) if (!events.some((e) => e.id === id)) known.delete(id);
          if (changed.length || !initialized) send("news", { events, alerts, snapshot: !initialized });
          if (isLocal() && changed.length)
            void localRequest("/pushed", { ids: changed.map((e) => e.id) }).catch(() => {});
          if (isPostgres() && changed.length)
            void markPostgresPushed(changed.map((e) => e.id)).catch(() => {});
          initialized = true;
          send("heartbeat", { at: new Date().toISOString() });
        } catch {
          send("status", { error: "Data connection interrupted" });
        } finally {
          busy = false;
        }
      };
      const interval = setInterval(
        () => {
          if (!isDemo() && !guard(request)) void refresh();
          else if (isDemo()) void refresh();
          else cleanup();
        },
        isLocal() || isPostgres() ? 1000 : isDemo() ? 1500 : 3000,
      );
      cleanup = () => {
        if (closed) return;
        closed = true;
        clearInterval(interval);
        subscriber?.disconnect();
        request.signal.removeEventListener("abort", cleanup);
        try {
          controller.close();
        } catch {
          /* already closed */
        }
      };
      request.signal.addEventListener("abort", cleanup);
      if (request.signal.aborted) {
        cleanup();
        return;
      }
      if (!isDemo() && !isLocal() && !isPostgres()) {
        subscriber = redis().duplicate();
        subscriber.on("message", () => {
          void refresh();
        });
        subscriber.on("error", () => send("status", { error: "Realtime connection interrupted" }));
        void subscriber
          .subscribe("macro:events", "macro:alerts")
          .catch(() => send("status", { error: "Realtime connection interrupted" }));
      }
      await refresh();
    },
    cancel() {
      cleanup();
    },
  });
  return new Response(body, {
    headers: {
      "Content-Type": "text/event-stream",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    },
  });
}
