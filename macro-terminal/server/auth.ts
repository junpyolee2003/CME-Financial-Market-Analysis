import { createHmac, timingSafeEqual } from "node:crypto";
import { isLocal } from "./local";
import { isDemo } from "./env";
export const SESSION_COOKIE = "macro-session";
export const SESSION_SECONDS = 60 * 60 * 24;
export function verifyPassword(input: string) {
  const expected = process.env.TERMINAL_PASSWORD ?? "";
  if (expected.length < 24) return false;
  const a = Buffer.from(input),
    b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}
export function createSession() {
  const expiry = String(Date.now() + SESSION_SECONDS * 1000);
  return `${expiry}.${signature(expiry)}`;
}
function signature(expiry: string) {
  return createHmac("sha256", process.env.TERMINAL_PASSWORD ?? "")
    .update(`macro:${expiry}`)
    .digest("hex");
}
export function authorized(request: Request): boolean {
  if (isLocal()) {
    const host = new URL(request.url).hostname;
    return (
      ["localhost", "127.0.0.1", "[::1]"].includes(host) &&
      request.headers.get("sec-fetch-site") !== "cross-site"
    );
  }
  if (isDemo()) return true;
  if ((process.env.TERMINAL_PASSWORD?.length ?? 0) < 24) return false;
  const cookie = request.headers
    .get("cookie")
    ?.split(";")
    .map((x) => x.trim())
    .find((x) => x.startsWith(`${SESSION_COOKIE}=`))
    ?.slice(SESSION_COOKIE.length + 1);
  if (!cookie) return false;
  const [expiry, sig] = cookie.split(".");
  const a = Buffer.from(sig ?? ""),
    b = Buffer.from(signature(expiry));
  return Number(expiry) > Date.now() && a.length === b.length && timingSafeEqual(a, b);
}
export function guard(request: Request, mutation = false): Response | null {
  if (!authorized(request)) return Response.json({ error: "Login required" }, { status: 401 });
  if (mutation) {
    const origin = request.headers.get("origin");
    const expected = process.env.APP_ORIGIN ?? new URL(request.url).origin;
    if (!origin || origin !== expected) return Response.json({ error: "Invalid origin" }, { status: 403 });
  }
  return null;
}
