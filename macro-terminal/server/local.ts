export function isLocal() {
  return process.env.PROCESSING_BACKEND === "local" && process.env.NODE_ENV !== "production";
}
export async function localRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`http://127.0.0.1:${process.env.LOCAL_SERVICE_PORT ?? "3101"}${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      authorization: `Bearer ${process.env.LOCAL_INGEST_TOKEN ?? ""}`,
      "content-type": "application/json",
    },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    cache: "no-store",
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) throw new Error(`Local processing service unavailable (${response.status})`);
  return response.json() as Promise<T>;
}
