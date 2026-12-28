import { readdirSync } from "node:fs";
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { NextRequest, type NextFetchEvent } from "next/server";

const mockAuth = vi.fn();

// Mirrors next-auth's wrapper form: auth(handler) resolves the session onto req.auth.
vi.mock("@/auth", () => ({
  auth: (handler: (req: NextRequest & { auth: unknown }) => Response) => async (req: NextRequest) =>
    handler(Object.assign(req, { auth: await mockAuth() })),
}));

async function callMiddleware(pathname: string) {
  const { default: middleware } = await import("./middleware");
  const request = new NextRequest(new URL(`https://app.test${pathname}`));
  // The wrapper is typed as NextMiddleware (Response | void); it always returns a Response.
  return (await middleware(request, {} as NextFetchEvent)) as Response;
}

// Every page's route: `(dashboard)/figma/page.tsx` is `/figma`.
const pageRoutes = readdirSync("src/app", { recursive: true, encoding: "utf8" })
  .filter((file) => /(^|\/)page\.tsx$/.test(file))
  .map((file) => {
    const segments = file.split("/").slice(0, -1);
    return "/" + segments.filter((segment) => !segment.startsWith("(")).join("/");
  });

describe("middleware", () => {
  beforeEach(() => {
    mockAuth.mockReset();
  });

  describe("public routes", () => {
    it("opens /login without a session", async () => {
      mockAuth.mockResolvedValue(null);
      const res = await callMiddleware("/login");
      expect(res.headers.get("location")).toBeNull();
      expect(res.headers.get("x-middleware-next")).toBe("1");
    });
  });

  describe("session refresh failed", () => {
    it.each([
      ["was refused, which ends the session", null],
      ["failed", { user: { role: "admin" }, error: "RefreshAccessTokenError" }],
    ])("redirects to /login when the refresh %s", async (_reason, session) => {
      mockAuth.mockResolvedValue(session);
      const res = await callMiddleware("/projects");
      expect(res.headers.get("location")).toBe("https://app.test/login?callbackUrl=%2Fprojects");
    });
  });

  describe("login redirect", () => {
    it("keeps the query string, so sign-in returns to the same view", async () => {
      mockAuth.mockResolvedValue(null);
      const res = await callMiddleware("/renderings?tab=failures");
      const location = new URL(res.headers.get("location") ?? "");
      expect(location.pathname).toBe("/login");
      expect(location.searchParams.get("callbackUrl")).toBe("/renderings?tab=failures");
    });
  });

  // Admin is asked for every page below.
  describe("routes open to every role", () => {
    it.each(
      ["/design-sync", "/unauthorized"].flatMap((route) =>
        ["developer", "viewer"].map((role) => [route, role]),
      ),
    )("opens %s for %s", async (route, role) => {
      mockAuth.mockResolvedValue({ user: { role } });
      const res = await callMiddleware(route);
      expect(res.headers.get("location")).toBeNull();
      expect(res.headers.get("x-middleware-next")).toBe("1");
    });
  });

  // A page missing from the role map is refused for everyone. Admin is in every entry.
  describe("every page has a role map entry or is public", () => {
    it("finds the pages", () => {
      expect(pageRoutes).toContain("/projects/[id]/workspace");
    });

    it.each(pageRoutes)("opens %s for admin", async (route) => {
      mockAuth.mockResolvedValue({ user: { role: "admin" } });
      const res = await callMiddleware(route);
      expect(res.headers.get("location")).toBeNull();
    });
  });

  describe("known route + allowed role", () => {
    it("calls next() for admin on /users", async () => {
      mockAuth.mockResolvedValue({ user: { role: "admin" } });
      const res = await callMiddleware("/users");
      expect(res.headers.get("location")).toBeNull();
      expect(res.headers.get("x-middleware-next")).toBe("1");
    });

    it("calls next() for viewer on /projects/123", async () => {
      mockAuth.mockResolvedValue({ user: { role: "viewer" } });
      const res = await callMiddleware("/projects/123");
      expect(res.headers.get("location")).toBeNull();
      expect(res.headers.get("x-middleware-next")).toBe("1");
    });
  });

  describe("known route + denied role", () => {
    it("redirects viewer away from /users (admin-only)", async () => {
      mockAuth.mockResolvedValue({ user: { role: "viewer" } });
      const res = await callMiddleware("/users");
      expect(res.headers.get("location")).toBe("https://app.test/unauthorized");
    });
  });

  describe("unknown route (default-deny)", () => {
    it("redirects authenticated user to /unauthorized for unmapped route", async () => {
      mockAuth.mockResolvedValue({ user: { role: "admin" } });
      const res = await callMiddleware("/secret-area");
      expect(res.headers.get("location")).toBe("https://app.test/unauthorized");
    });
  });

  describe("auth() throws", () => {
    let warnSpy: ReturnType<typeof vi.spyOn>;

    beforeEach(() => {
      warnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
    });

    afterEach(() => {
      warnSpy.mockRestore();
    });

    it.each(["/projects", "/login"])("logs structured warn and opens %s", async (pathname) => {
      mockAuth.mockRejectedValue(new Error("session-decode-failed"));
      const res = await callMiddleware(pathname);
      expect(res.headers.get("location")).toBeNull();
      expect(res.headers.get("x-middleware-next")).toBe("1");
      expect(warnSpy).toHaveBeenCalledWith(
        "middleware.auth_failed",
        expect.objectContaining({
          pathname,
          err: "session-decode-failed",
        }),
      );
    });
  });
});
