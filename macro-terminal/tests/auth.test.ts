import { afterEach, expect, it, vi } from "vitest";
import { authorized, createSession, guard, verifyPassword } from "@/server/auth";
afterEach(() => vi.unstubAllEnvs());
it("fails closed in live mode without a configured password", () => {
  vi.stubEnv("NEWS_SOURCE", "telegram");
  vi.stubEnv("TERMINAL_PASSWORD", "");
  expect(authorized(new Request("http://localhost:3000/api/events"))).toBe(false);
});
it("issues signed sessions and rejects forged or expired sessions", () => {
  vi.stubEnv("NEWS_SOURCE", "telegram");
  vi.stubEnv("TERMINAL_PASSWORD", "test-password-with-at-least-24-characters");
  const token = createSession();
  const req = (cookie: string) =>
    new Request("http://localhost:3000/api/events", { headers: { cookie: `macro-session=${cookie}` } });
  expect(authorized(req(token))).toBe(true);
  expect(authorized(req(token + "x"))).toBe(false);
  expect(authorized(req("1.fake"))).toBe(false);
  expect(verifyPassword("wrong")).toBe(false);
});
it("rejects cross-origin settings mutations even in demo mode", () => {
  vi.stubEnv("NEWS_SOURCE", "mock");
  vi.stubEnv("APP_ORIGIN", "http://localhost:3000");
  const request = new Request("http://localhost:3000/api/settings", {
    method: "PUT",
    headers: { origin: "https://other.example" },
  });
  expect(guard(request, true)?.status).toBe(403);
});
