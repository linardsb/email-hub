import type { Session } from "next-auth";

// Client-side token cache (60s TTL, or less when the token expires sooner)
let cachedToken: string | null = null;
let cacheExpiry = 0;

// The session check that 401s arriving together share, so they sign out once
let unauthorizedCheck: Promise<void> | null = null;

const DEFAULT_TIMEOUT_MS = 30_000;
export const LONG_TIMEOUT_MS = 120_000;

/**
 * Fetch with automatic JWT authentication and request timeout.
 * Works in both server components and client components.
 * - Server: dynamically imports auth() from Auth.js
 * - Client: dynamically imports getSession() from next-auth/react
 * In the browser, a 401 after the session has ended goes to /login;
 * a 401 with a live session is returned as it is.
 */
export async function authFetch(
  input: RequestInfo | URL,
  init?: RequestInit & { timeoutMs?: number },
): Promise<Response> {
  const token = await getAccessToken();

  const headers = new Headers(init?.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const timeoutMs = init?.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const timeoutController = new AbortController();
  const timeoutId = setTimeout(() => timeoutController.abort(), timeoutMs);

  const combinedSignal = init?.signal
    ? AbortSignal.any([init.signal, timeoutController.signal])
    : timeoutController.signal;

  let res: Response;
  try {
    res = await fetch(input, {
      ...init,
      headers,
      signal: combinedSignal,
    });
  } finally {
    clearTimeout(timeoutId);
  }

  if (res.status === 401 && typeof window !== "undefined") {
    await endSessionIfGone();
  }
  return res;
}

/**
 * Ask Auth.js whether the session still exists; sign out only when it says no.
 * A session with `error` set is still renewable, and a failed read proves nothing.
 * Plain fetch, not getSession(): getSession() returns null for a failed read too.
 */
function endSessionIfGone(): Promise<void> {
  unauthorizedCheck ??= (async () => {
    try {
      const res = await fetch("/api/auth/session");
      if (!res.ok) return;
      const session = (await res.json()) as Session | null;
      if (!session?.user) await logOut();
    } catch {
      // Unknown or failed: keep the session; a later 401 checks again.
    }
  })().finally(() => {
    unauthorizedCheck = null;
  });
  return unauthorizedCheck;
}

export async function getAccessToken(): Promise<string | null> {
  if (typeof window === "undefined") {
    // Server context
    try {
      const { auth } = await import("../../auth");
      const session = await auth();
      return session?.accessToken ?? null;
    } catch {
      return null;
    }
  }

  // Client context with caching
  if (cachedToken && Date.now() < cacheExpiry) {
    return cachedToken;
  }

  try {
    const { getSession } = await import("next-auth/react");
    const session: Session | null = await getSession();
    const token = session?.accessToken ?? null;

    if (!token) {
      console.warn("[authFetch] No access token in session", {
        hasSession: Boolean(session),
        keys: session ? Object.keys(session) : [],
      });
    }

    if (session && token) {
      cachedToken = token;
      cacheExpiry = Date.now() + Math.min(60_000, session.accessTokenExpiresIn);
    }

    return token;
  } catch (err) {
    console.error("[authFetch] getSession failed", err);
    return null;
  }
}

/**
 * Clear the client-side token cache.
 * Call when tokens are refreshed; logOut() calls it too.
 */
export function clearTokenCache(): void {
  cachedToken = null;
  cacheExpiry = 0;
}

/** End the session in this browser and on the backend (events.signOut in auth.ts), then go to /login. */
export async function logOut(): Promise<void> {
  clearTokenCache();
  const { signOut } = await import("next-auth/react");
  await signOut({ callbackUrl: "/login" });
}
