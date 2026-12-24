import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { NextRequest } from "next/server";
import { createElement } from "react";
import { decode, encode } from "next-auth/jwt";
import { useSession } from "next-auth/react";
import { act, cleanup, render } from "@testing-library/react";
import { handlers } from "@/auth";
import RootLayout from "@/app/layout";
import { clearTokenCache, getAccessToken } from "@/lib/auth-fetch";
import { GET } from "./route";

// Real next-auth against a fake backend that rotates refresh tokens the way
// app/auth/token.py does: a used token is refused once 10 seconds have passed.
const SECRET = vi.hoisted(() => {
  const secret = crypto.randomUUID();
  process.env.AUTH_SECRET = secret; // read when @/auth is imported
  // jsdom replaces Uint8Array, and next-auth's encryption rejects Node's own buffers then.
  globalThis.Uint8Array = Object.getPrototypeOf(Buffer) as Uint8ArrayConstructor;
  return secret;
});
const ORIGIN = "http://app.test";
const COOKIE = "authjs.session-token";
const ACCESS_LIFETIME_MS = 30 * 60_000;

// Next.js serves headers() from the request being handled; outside Next we set it.
let requestHeaders = new Headers();
vi.mock("next/headers", () => ({ headers: () => requestHeaders, cookies: vi.fn() }));

function accessToken(expiresAt: number): string {
  return `h.${btoa(JSON.stringify({ exp: Math.floor(expiresAt / 1000) }))}.s`;
}

/** What role-dependent controls (approve, feedback, QA override) read. */
function RoleProbe() {
  return createElement("output", null, useSession().data?.user?.role ?? "signed out");
}
const shownRole = () => document.querySelector("output")?.textContent;

describe("session refresh around the /api/v1 proxy", () => {
  let jar: string;
  let accessLifetimeMs: number;
  let usedAt: Map<string, number>;
  let issued: number;
  let refreshCalls: number;
  let locked: boolean;
  let sessionReads: number; // in flight
  let webServerDown: boolean;
  let failedReads: number;
  let proxiedAuth: (string | null)[];
  let releaseSlow: () => void;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    accessLifetimeMs = ACCESS_LIFETIME_MS;
    usedAt = new Map();
    issued = 0;
    refreshCalls = 0;
    locked = false;
    sessionReads = 0;
    webServerDown = false;
    failedReads = 0;
    proxiedAuth = [];
    vi.stubGlobal("fetch", async (input: string, init: RequestInit) => {
      if (input === "/api/auth/session") {
        if (webServerDown) {
          if (++failedReads % 2) throw new TypeError("Failed to fetch");
          return new Response("<html>Bad Gateway</html>", { status: 502 });
        }
        sessionReads++;
        const res = await handlers.GET(browserRequest(input));
        storeCookies(res);
        sessionReads--;
        return res;
      }
      if (!input.endsWith("/api/v1/auth/refresh")) {
        proxiedAuth.push(new Headers(init.headers).get("authorization"));
        if (input.endsWith("/run")) {
          await new Promise<void>((resolve) => (releaseSlow = resolve));
        }
        return new Response("ok");
      }
      refreshCalls++;
      if (locked) return new Response(null, { status: 423 });
      const { refresh_token } = JSON.parse(init.body as string) as { refresh_token: string };
      const firstUse = usedAt.get(refresh_token);
      if (firstUse !== undefined && Date.now() - firstUse >= 10_000) {
        return new Response(null, { status: 401 });
      }
      usedAt.set(refresh_token, firstUse ?? Date.now());
      return Response.json({
        access_token: accessToken(Date.now() + accessLifetimeMs),
        refresh_token: `R${++issued}`,
      });
    });
  });

  afterEach(() => {
    cleanup();
    clearTokenCache();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  async function signedIn(expiresInMs: number) {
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
    await signedIn(-1000);
    const first = await getAccessToken();

    wait(ACCESS_LIFETIME_MS - 40_000);
    expect(await getAccessToken()).toBe(first); // 40 s left: still good, cached again
    wait(30_000);
    expect(await getAccessToken()).not.toBe(first); // 10 s left
  });

  /** Mount the real layout; nothing on the page fetches. Returns a way to let time pass. */
  async function openPage() {
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    vi.stubGlobal("matchMedia", () => ({ matches: false, addListener() {}, removeListener() {} }));
    const passTime = (ms: number) =>
      act(async () => {
        vi.advanceTimersByTime(ms);
        do
          await new Promise((resolve) => setTimeout(resolve, 5)); // real time
        while (sessionReads > 0);
      });
    render(await RootLayout({ children: createElement(RoleProbe) }), { container: document });
    await passTime(0);
    return () => passTime(1000);
  }

  async function expectImageLoads(message: string) {
    await GET(browserRequest("/api/v1/design-sync/assets/1/hero.png"));
    const sent = proxiedAuth.at(-1)?.split(".")[1] ?? "";
    const { exp } = JSON.parse(atob(sent)) as { exp: number };
    expect(exp * 1000, message).toBeGreaterThan(Date.now());
  }

  it("keeps images loading on a page left open past expiry with no client fetch", async () => {
    accessLifetimeMs = 60_000; // the shortest AUTH__ACCESS_TOKEN_EXPIRE_MINUTES allows
    await signedIn(-1000); // so every token below comes from a real refresh
    const passOneSecond = await openPage();

    for (let second = 0; second < 200; second++) {
      await expectImageLoads(`token sent after ${second} s`);
      await passOneSecond();
    }
  });

  it("keeps an open page signed in and renewed after session reads fail for a while", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {}); // next-auth logs each failed read
    accessLifetimeMs = 60_000;
    await signedIn(-1000);
    const passOneSecond = await openPage();

    webServerDown = true;
    for (let second = 0; second < 50; second++) {
      await passOneSecond();
      expect(shownRole()).toBe("admin");
    }
    expect(failedReads).toBeGreaterThanOrEqual(3);
    webServerDown = false;
    for (let second = 0; second < 15; second++) await passOneSecond();

    for (let second = 0; second < 90; second++) {
      await expectImageLoads(`token sent ${second} s after recovery`);
      expect(shownRole()).toBe("admin");
      await passOneSecond();
    }
  });

  it("ends a session whose refresh token was refused, and the open page learns of it", async () => {
    await signedIn(60_000);
    usedAt.set("R0", 0); // used long ago
    const passOneSecond = await openPage();
    for (let second = 0; second < 60; second++) await passOneSecond();
    expect(jar).toBe("");
    expect(refreshCalls).toBe(1);

    for (let second = 0; second < 60; second++) await passOneSecond();
    expect(refreshCalls).toBe(1); // reads go on, the backend is left alone

    expect(await getAccessToken()).toBeNull(); // what any client fetch does first
    await passOneSecond();
    expect(shownRole()).toBe("signed out");
  });

  it("retries a failed refresh at a bounded rate from any number of tabs, then recovers", async () => {
    await signedIn(-1000);
    locked = true;
    const passOneSecond = await openPage();
    for (let second = 0; second < 60; second++) {
      await passOneSecond();
      await pollSession(); // another tab
    }
    expect(refreshCalls).toBeLessThanOrEqual(7); // all users share 30 a minute

    locked = false;
    for (let second = 0; second < 15; second++) await passOneSecond();
    const session = await pollSession();
    expect(session?.refreshToken).toBe("R1");
    expect(session?.error).toBeUndefined();
  });
});
