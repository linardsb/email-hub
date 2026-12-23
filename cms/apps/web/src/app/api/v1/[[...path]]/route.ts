import type { NextAuthRequest } from "next-auth";
import { auth } from "../../../../../auth";

const BACKEND_URL = (() => {
  const url = process.env.BACKEND_URL;
  if (url) return url;
  if (process.env.NODE_ENV === "production") {
    throw new Error("BACKEND_URL is required in production");
  }
  return "http://localhost:8891";
})();

/**
 * Proxy all /api/v1/* requests to the FastAPI backend.
 * Injects the JWT access token from the NextAuth session. Wrapped in `auth()` so a
 * session refreshed here writes its cookie back: the backend rotates refresh tokens,
 * and this route sits outside the middleware matcher.
 */
async function proxy(req: NextAuthRequest) {
  const url = new URL(req.url);
  const target = `${BACKEND_URL}${url.pathname}${url.search}`;

  const headers = new Headers(req.headers);
  headers.delete("host");
  headers.delete("cookie"); // Don't forward session cookies to backend

  // Forward client IP so backend rate limiter can distinguish users
  if (!headers.has("X-Real-IP")) {
    const forwarded = req.headers.get("x-forwarded-for");
    const clientIp =
      forwarded?.split(",")[0]?.trim() ?? req.headers.get("x-real-ip") ?? "127.0.0.1";
    headers.set("X-Real-IP", clientIp);
  }

  // Always overwrite Authorization with the session token when a session exists.
  // Never trust a client-supplied Authorization header on this proxy.
  const accessToken = req.auth?.accessToken;
  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  } else {
    headers.delete("Authorization");
  }

  const res = await fetch(target, {
    method: req.method,
    headers,
    body: req.body,
    // @ts-expect-error -- duplex required for streaming body in Node 18+
    duplex: "half",
  });

  return new Response(res.body, {
    status: res.status,
    statusText: res.statusText,
    headers: res.headers,
  });
}

const handler = auth(proxy);

export const GET = handler;
export const POST = handler;
export const PUT = handler;
export const PATCH = handler;
export const DELETE = handler;
