import NextAuth, { type NextAuthConfig } from "next-auth";
import Credentials from "next-auth/providers/credentials";
import type { JWT } from "next-auth/jwt";

// Role type generated from auth_roles configuration
export type AppRole = "admin" | "developer" | "viewer";

const VALID_ROLES: AppRole[] = ["admin", "developer", "viewer"];

const API_BASE = process.env.INTERNAL_API_URL || "http://localhost:8891";

/** Matches backend LoginResponse schema */
interface LoginResponseData {
  id: number;
  email: string;
  name: string;
  role: AppRole;
  access_token: string;
  refresh_token: string;
}

/**
 * How often an open page reads the session (see session-keep-alive.tsx). Images load through the
 * /api/v1 proxy, which cannot refresh, so the page must renew the session by itself.
 */
export const SESSION_POLL_SECONDS = 15;

/** Refresh this long before the access token expires: two polls, so one can be late or fail. */
const REFRESH_EARLY_MS = 2 * SESSION_POLL_SECONDS * 1000;

/** Wait this long after a failed refresh. Every tab reads the session, and all users share one limit. */
const REFRESH_RETRY_MS = 10_000;

function getExpFromToken(token: string): number {
  try {
    const parts = token.split(".");
    if (!parts[1]) return Date.now() + 15 * 60 * 1000;
    const payload = JSON.parse(atob(parts[1]));
    return (payload.exp as number) * 1000 - REFRESH_EARLY_MS;
  } catch {
    return Date.now() + 15 * 60 * 1000; // conservative fallback
  }
}

async function refreshAccessToken(token: JWT): Promise<JWT | null> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: token.refreshToken }),
    });

    // Refused for good: end the session, or every open page keeps retrying this token.
    if (res.status === 401) return null;
    if (!res.ok) throw new Error(`refresh failed: ${res.status}`);

    // The backend rotates the refresh token: the one sent is refused after a
    // 10-second grace window, so store the new one. It reaches the browser only
    // through a response that sets the session cookie, and must do so quickly:
    // /api/auth/session and middleware.ts refresh, the /api/v1 proxy does not.
    const data: { access_token: string; refresh_token: string } = await res.json();
    return {
      ...token,
      accessToken: data.access_token,
      refreshToken: data.refresh_token,
      accessTokenExpires: getExpFromToken(data.access_token),
      // Clear an error left by an earlier failed refresh: middleware signs out on it.
      error: undefined,
    };
  } catch {
    return {
      ...token,
      error: "RefreshAccessTokenError",
      accessTokenExpires: Date.now() + REFRESH_RETRY_MS,
    };
  }
}

const config: NextAuthConfig = {
  pages: {
    signIn: "/login",
  },
  session: {
    strategy: "jwt",
    maxAge: 7 * 24 * 60 * 60,
  },
  providers: [
    Credentials({
      name: "credentials",
      credentials: {
        username: { label: "Username", type: "text" },
        password: { label: "Password", type: "password" },
      },
      async authorize(credentials) {
        if (!credentials?.username || !credentials?.password) return null;

        try {
          // Backend LoginRequest expects { email, password }
          const res = await fetch(`${API_BASE}/api/v1/auth/login`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              email: credentials.username,
              password: credentials.password,
            }),
          });

          if (!res.ok) return null;

          const data: LoginResponseData = await res.json();
          const role = VALID_ROLES.includes(data.role as AppRole) ? data.role : "viewer";

          return {
            id: String(data.id),
            name: data.name,
            email: data.email,
            role,
            accessToken: data.access_token,
            refreshToken: data.refresh_token,
          };
        } catch {
          return null;
        }
      },
    }),
  ],
  callbacks: {
    async jwt({ token, user }) {
      if (user) {
        return {
          ...token,
          accessToken: user.accessToken,
          refreshToken: user.refreshToken,
          role: user.role,
          userId: user.id,
          accessTokenExpires: getExpFromToken(user.accessToken),
        };
      }

      if (Date.now() < (token.accessTokenExpires as number)) {
        return token;
      }

      return refreshAccessToken(token);
    },
    async session({ session, token }) {
      return {
        ...session,
        accessToken: token.accessToken as string,
        accessTokenExpiresIn: (token.accessTokenExpires as number) - Date.now(),
        user: {
          ...session.user,
          id: token.userId as string,
          role: token.role as AppRole,
        },
        error: token.error as string | undefined,
      };
    },
  },
  events: {
    // Runs before the session cookie is cleared; Auth.js logs a throw and clears it anyway.
    // Sends both tokens: a session read in flight can put the old cookie back afterwards,
    // and with both revoked that cookie is useless.
    async signOut(message) {
      const token = "token" in message ? message.token : null;
      if (!token?.refreshToken) return;
      const res = await fetch(`${API_BASE}/api/v1/auth/logout`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token.accessToken && { Authorization: `Bearer ${token.accessToken}` }),
        },
        body: JSON.stringify({ refresh_token: token.refreshToken }),
        signal: AbortSignal.timeout(5000),
      });
      if (!res.ok) throw new Error(`logout failed: ${res.status}`);
    },
  },
};

export const { handlers, auth, signIn, signOut } = NextAuth(config);

/**
 * Read the session without refreshing it. For requests that can take longer than the
 * refresh token's grace window: a refresh there would hold back the only copy of the
 * new token. Call with no arguments, which also writes no cookie.
 */
export const { auth: readSession } = NextAuth({
  ...config,
  callbacks: { ...config.callbacks, jwt: ({ token }) => token },
});

declare module "next-auth" {
  interface User {
    role: AppRole;
    accessToken: string;
    refreshToken: string;
  }
  interface Session {
    accessToken: string;
    /** Milliseconds the access token may still be used for, when the session was read. */
    accessTokenExpiresIn: number;
    error?: string;
    user: {
      id: string;
      name?: string | null;
      email?: string | null;
      image?: string | null;
      role: AppRole;
    };
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    accessToken?: string;
    refreshToken?: string;
    role?: AppRole;
    userId?: string;
    accessTokenExpires?: number;
    error?: string;
  }
}
