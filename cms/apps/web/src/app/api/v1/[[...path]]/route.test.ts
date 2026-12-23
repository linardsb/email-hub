// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { decode, encode } from "next-auth/jwt";

// Real next-auth, not mocked: this proves the rotated refresh token reaches the browser.
const SECRET = crypto.randomUUID();
const COOKIE = "authjs.session-token";

function jwtWithExp(expSeconds: number): string {
  const body = btoa(JSON.stringify({ exp: expSeconds }));
  return `h.${body}.s`;
}

describe("/api/v1 proxy session refresh", () => {
  const backend = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubEnv("AUTH_SECRET", SECRET);
    vi.stubEnv("AUTH_TRUST_HOST", "true");
    vi.stubGlobal("fetch", backend);
    backend.mockImplementation(async (input) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.endsWith("/api/v1/auth/refresh")) {
        return Response.json({
          access_token: jwtWithExp(Math.floor(Date.now() / 1000) + 1800),
          refresh_token: "rotated-refresh",
        });
      }
      return new Response("ok");
    });
  });

  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  it("writes the rotated refresh token into the session cookie and clears a stale error", async () => {
    const session = await encode({
      secret: SECRET,
      salt: COOKIE,
      token: {
        sub: "1",
        userId: "1",
        role: "admin",
        accessToken: "expired-access",
        refreshToken: "old-refresh",
        accessTokenExpires: Date.now() - 1000,
        error: "RefreshAccessTokenError",
      },
    });
    const { GET } = await import("./route");
    const req = new NextRequest("http://app.test/api/v1/projects", {
      headers: { cookie: `${COOKIE}=${session}`, host: "app.test", "x-forwarded-proto": "http" },
    });

    // Typed as AppRouteHandlerFn (Response | void); the wrapper always returns a Response.
    const res = (await GET(req, { params: Promise.resolve({}) })) as Response;

    const setCookie = res.headers.getSetCookie().find((c) => c.startsWith(`${COOKIE}=`));
    expect(setCookie).toBeDefined();
    const value = setCookie!.slice(COOKIE.length + 1).split(";")[0]!;
    const stored = await decode({ secret: SECRET, salt: COOKIE, token: value });
    expect(stored?.refreshToken).toBe("rotated-refresh");
    expect(stored?.error).toBeUndefined();
  });
});
