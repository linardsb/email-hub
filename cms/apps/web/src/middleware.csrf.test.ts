// @vitest-environment node
import { describe, it, expect, vi } from "vitest";
import { NextRequest, type NextFetchEvent } from "next/server";
import middleware from "./middleware";

// Auth.js reads these when "@/auth" is imported.
vi.hoisted(() => {
  process.env.AUTH_SECRET = crypto.randomUUID();
  process.env.AUTH_TRUST_HOST = "true";
});

describe("middleware with the real Auth.js", () => {
  // Without it, parallel first auth requests each get their own CSRF cookie and sign-in can be refused.
  it("serves /login with the CSRF cookie", async () => {
    const request = new NextRequest("http://app.test/login", {
      headers: { host: "app.test", "x-forwarded-proto": "http" },
    });
    const res = (await middleware(request, {} as NextFetchEvent)) as Response;

    expect(res.headers.get("location")).toBeNull();
    expect(res.headers.getSetCookie()).toContainEqual(
      expect.stringMatching(/^authjs\.csrf-token=./),
    );
  });
});
