import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api-error";
import { authFetch, clearTokenCache } from "../auth-fetch";
import { fetcher } from "../swr-fetcher";

const signOut = vi.hoisted(() => vi.fn());
vi.mock("next-auth/react", () => ({
  getSession: async () => ({ accessToken: "t", accessTokenExpiresIn: 60_000 }),
  signOut,
}));

type SessionRead = () => Promise<Response>;
const ended: SessionRead = async () => Response.json(null);

let apiStatus: number;
let sessionRead: SessionRead;
let sessionReads: number;

beforeEach(() => {
  apiStatus = 401;
  sessionRead = ended;
  sessionReads = 0;
  signOut.mockReset();
  vi.stubGlobal("fetch", async (input: string) => {
    if (input === "/api/auth/session") {
      sessionReads++;
      return sessionRead();
    }
    return new Response(null, { status: apiStatus });
  });
});

afterEach(() => {
  clearTokenCache();
  vi.unstubAllGlobals();
});

describe("a 401 after the session has ended", () => {
  it("leads to /login through authFetch, and the 401 still reaches the caller", async () => {
    const res = await authFetch("/api/v1/components");

    expect(res.status).toBe(401);
    expect(signOut).toHaveBeenCalledExactlyOnceWith({ callbackUrl: "/login" });
  });

  it("leads to /login through the SWR fetcher, which still rejects with the 401", async () => {
    const read = fetcher("/api/v1/components");

    await expect(read).rejects.toBeInstanceOf(ApiError);
    await expect(read).rejects.toMatchObject({ status: 401 });
    expect(signOut).toHaveBeenCalledExactlyOnceWith({ callbackUrl: "/login" });
  });

  it("signs out once when several requests get a 401 at the same time", async () => {
    let answer!: () => void;
    const answered = new Promise<void>((resolve) => (answer = resolve));
    sessionRead = async () => {
      await answered; // hold the check open until all three 401s have arrived
      return ended();
    };

    const requests = [1, 2, 3].map(() => authFetch("/api/v1/components"));
    await vi.waitFor(() => expect(sessionReads).toBe(1));
    await new Promise((resolve) => setTimeout(resolve, 10));
    answer();
    await Promise.all(requests);

    expect(sessionReads).toBe(1);
    expect(signOut).toHaveBeenCalledOnce();
  });
});

describe("a 401 while the session may still be live", () => {
  it.each<[string, SessionRead]>([
    ["a session comes back", async () => Response.json({ user: { id: "1" }, accessToken: "t" })],
    [
      "the last refresh failed and will be retried",
      async () => Response.json({ user: { id: "1" }, error: "RefreshAccessTokenError" }),
    ],
    [
      "the session read fails",
      async () => {
        throw new TypeError("Failed to fetch");
      },
    ],
    ["the web server answers 502", async () => new Response("Bad Gateway", { status: 502 })],
  ])("does not sign the user out when %s", async (_, read) => {
    sessionRead = read;

    const res = await authFetch("/api/v1/components");

    expect(res.status).toBe(401);
    expect(sessionReads).toBe(1);
    expect(signOut).not.toHaveBeenCalled();
  });
});

it.each([403, 500])("does not read the session on a %i", async (status) => {
  apiStatus = status;

  await authFetch("/api/v1/components");

  expect(sessionReads).toBe(0);
  expect(signOut).not.toHaveBeenCalled();
});
