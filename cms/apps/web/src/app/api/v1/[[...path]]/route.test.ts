// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { decode, encode } from "next-auth/jwt";
import { getSession } from "next-auth/react";
import { handlers } from "@/auth";
import { getAccessToken } from "@/lib/auth-fetch";
import { GET } from "./route";

// Real next-auth against a fake backend that rotates refresh tokens the way
// app/auth/token.py does: a used token is refused once 10 seconds have passed.
const SECRET = vi.hoisted(() => {
  const secret = crypto.randomUUID();
  process.env.AUTH_SECRET = secret; // read when @/auth is imported
  return secret;
});
const ORIGIN = "http://app.test";
const COOKIE = "authjs.session-token";
const ACCESS_LIFETIME_MS = 30 * 60_000;

// Next.js serves headers() from the request being handled; outside Next we set it.
let requestHeaders = new Headers();
vi.mock("next/headers", () => ({ headers: () => requestHeaders, cookies: vi.fn() }));
vi.mock("next-auth/react", () => ({ getSession: vi.fn() }));

function accessToken(expiresAt: number): string {
  return `h.${btoa(JSON.stringify({ exp: Math.floor(expiresAt / 1000) }))}.s`;
}

describe("session refresh around the /api/v1 proxy", () => {
  let jar: string;
  let usedAt: Map<string, number>;
  let issued: number;
  let proxiedAuth: (string | null)[];
  let releaseSlow: () => void;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    usedAt = new Map();
    issued = 0;
    proxiedAuth = [];
    vi.stubGlobal("fetch", async (input: string, init: RequestInit) => {
      if (!input.endsWith("/api/v1/auth/refresh")) {
        proxiedAuth.push(new Headers(init.headers).get("authorization"));
        await new Promise<void>((resolve) => (releaseSlow = resolve));
        return new Response("ok");
      }
      const { refresh_token } = JSON.parse(init.body as string) as { refresh_token: string };
      const firstUse = usedAt.get(refresh_token);
      if (firstUse !== undefined && Date.now() - firstUse >= 10_000) {
        return new Response(null, { status: 401 });
      }
      usedAt.set(refresh_token, firstUse ?? Date.now());
      return Response.json({
        access_token: accessToken(Date.now() + ACCESS_LIFETIME_MS),
        refresh_token: `R${++issued}`,
      });
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  async function signedIn(expiresInMs: number, extra: object = {}) {
    const expires = Date.now() + expiresInMs;
    jar = await encode({
      secret: SECRET,
      salt: COOKIE,
      token: {
        userId: "1",
        role: "admin",
        accessToken: accessToken(expires),
        refreshToken: "R0",
        accessTokenExpires: expires,
        ...extra,
      },
    });
  }

  function browserRequest(path: string): NextRequest {
    requestHeaders = new Headers({
      cookie: `${COOKIE}=${jar}`,
      host: "app.test",
      "x-forwarded-proto": "http",
    });
    return new NextRequest(`${ORIGIN}${path}`, { headers: requestHeaders });
  }

  function storeCookies(res: Response) {
    const cookie = res.headers.getSetCookie().find((c) => c.startsWith(`${COOKIE}=`));
    if (cookie) jar = cookie.slice(COOKIE.length + 1).split(";")[0] ?? "";
  }

  /** What the browser does on focus or before a fetch: GET /api/auth/session. */
  async function pollSession() {
    storeCookies(await handlers.GET(browserRequest("/api/auth/session")));
    return decode({ secret: SECRET, salt: COOKIE, token: jar });
  }

  async function startSlowRequest() {
    const pending = GET(browserRequest("/api/v1/blueprints/run"));
    await vi.waitFor(() => expect(proxiedAuth).toHaveLength(1));
    return async () => {
      releaseSlow();
      storeCookies(await pending);
    };
  }

  const wait = (ms: number) => vi.setSystemTime(Date.now() + ms);

  it("keeps the rotated token when a request started before the refresh ends after it", async () => {
    await signedIn(60_000);
    const sent = (await decode({ secret: SECRET, salt: COOKIE, token: jar }))?.accessToken;
    const finishSlowRequest = await startSlowRequest();
    expect(proxiedAuth).toEqual([`Bearer ${sent}`]);

    wait(61_000);
    expect((await pollSession())?.refreshToken).toBe("R1");
    wait(20_000);
    await finishSlowRequest();

    wait(ACCESS_LIFETIME_MS);
    const session = await pollSession();
    expect(session?.refreshToken).toBe("R2");
    expect(session?.error).toBeUndefined();
  });

  it("does not hold back a rotated token when the session has already expired", async () => {
    await signedIn(-1000);
    const finishSlowRequest = await startSlowRequest();

    wait(20_000);
    const session = await pollSession();
    expect(session?.refreshToken).toBe("R1");
    expect(session?.error).toBeUndefined();

    await finishSlowRequest();
    expect((await decode({ secret: SECRET, salt: COOKIE, token: jar }))?.refreshToken).toBe("R1");
  });

  it("gives the client a new access token before the cached one expires", async () => {
    vi.stubGlobal("window", {}); // getAccessToken takes its browser path
    vi.mocked(getSession).mockImplementation(async () => {
      const res = await handlers.GET(browserRequest("/api/auth/session"));
      storeCookies(res);
      return res.json();
    });
    await signedIn(-1000);
    const first = await getAccessToken();

    wait(ACCESS_LIFETIME_MS - 40_000);
    expect(await getAccessToken()).toBe(first); // 40 s left: still good, cached again
    wait(30_000);
    expect(await getAccessToken()).not.toBe(first); // 10 s left
  });

  it("clears an earlier refresh error once a refresh succeeds", async () => {
    await signedIn(-1000, { error: "RefreshAccessTokenError" });
    expect((await pollSession())?.error).toBeUndefined();
  });
});
