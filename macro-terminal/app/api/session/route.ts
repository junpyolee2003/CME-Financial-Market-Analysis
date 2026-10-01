import { isLocal } from "@/server/local";
import { createSession, SESSION_COOKIE, SESSION_SECONDS, verifyPassword } from "@/server/auth";
import { redis } from "@/server/redis";
import { db } from "@/server/db";
import { LOGIN_RATE_LIMIT } from "@/core/postgres-sql";
import { isDemo, isPostgres } from "@/server/env";
import { NextResponse } from "next/server";
export async function POST(request: Request) {
  if (request.headers.get("origin") !== (process.env.APP_ORIGIN ?? new URL(request.url).origin))
    return Response.json({ error: "Invalid origin" }, { status: 403 });
  if (!isDemo() && !isLocal()) {
    try {
      const key = "macro:login-attempts";
      const count = isPostgres()
        ? (await db().$queryRawUnsafe<{ count: number }[]>(LOGIN_RATE_LIMIT))[0].count
        : await redis().incr(key);
      if (!isPostgres() && count === 1) await redis().expire(key, 60);
      if (count > 10)
        return Response.json({ error: "Too many attempts. Retry in one minute." }, { status: 429 });
    } catch {
      return Response.json({ error: "Session service unavailable" }, { status: 503 });
    }
  }
  const body = (await request.json().catch(() => null)) as { password?: unknown } | null;
  if (typeof body?.password !== "string" || !verifyPassword(body.password))
    return Response.json({ error: "Invalid terminal password" }, { status: 401 });
  const response = NextResponse.json({ ok: true });
  response.cookies.set(SESSION_COOKIE, createSession(), {
    httpOnly: true,
    sameSite: "strict",
    secure: new URL(process.env.APP_ORIGIN ?? request.url).protocol === "https:",
    path: "/",
    maxAge: SESSION_SECONDS,
  });
  return response;
}
export async function DELETE(request: Request) {
  if (request.headers.get("origin") !== (process.env.APP_ORIGIN ?? new URL(request.url).origin))
    return Response.json({ error: "Invalid origin" }, { status: 403 });
  const response = NextResponse.json({ ok: true });
  response.cookies.delete(SESSION_COOKIE);
  return response;
}
