import { auth } from "@/auth";
import { NextFetchEvent, NextRequest, NextResponse } from "next/server";
import type { AppRole } from "@/auth";
import type { NextAuthRequest } from "next-auth";

// This file must sit beside src/app: `next dev` does not load it from the package root.

// Route permission map — configure which roles can access each route
const ROLE_PERMISSIONS: Record<string, AppRole[]> = {
  "/": ["admin", "developer", "viewer"],
  "/projects": ["admin", "developer", "viewer"],
  "/example": ["admin", "developer", "viewer"],
  "/components": ["admin", "developer", "viewer"],
  "/users": ["admin"],
  "/approvals": ["admin", "developer", "viewer"],
  "/connectors": ["admin", "developer", "viewer"],
  "/intelligence": ["admin", "developer", "viewer"],
  "/knowledge": ["admin", "developer", "viewer"],
  "/figma": ["admin", "developer", "viewer"],
  "/design-sync": ["admin", "developer", "viewer"],
  "/briefs": ["admin", "developer", "viewer"],
  "/renderings": ["admin", "developer", "viewer"],
  "/ecosystem": ["admin", "developer", "viewer"],
  "/settings": ["admin", "developer"],
  "/unauthorized": ["admin", "developer", "viewer"],
};

const PUBLIC_ROUTES = ["/login"];

function getRouteKey(pathname: string): string | null {
  for (const route of Object.keys(ROLE_PERMISSIONS)) {
    if (pathname === route || pathname.startsWith(route + "/")) {
      return route;
    }
  }
  return null;
}

function isPublicRoute(pathname: string): boolean {
  return PUBLIC_ROUTES.some((r) => pathname === r || pathname.startsWith(r + "/"));
}

// The wrapper form resolves the session and writes any Set-Cookie from it onto the
// response. A bare `auth()` would run the refresh and drop the cookie, leaving the
// browser with a refresh token the backend has already rotated away.
// `_event` is typed so TypeScript picks the middleware overload, not the route-handler one.
const authorize = auth((request: NextAuthRequest, _event: NextFetchEvent) => {
  const { pathname } = request.nextUrl;

  // Public pages need no session, but still come through this wrapper: it sets the CSRF cookie
  // with the page. Without it, the page's first auth requests would each be given a different one.
  if (isPublicRoute(pathname)) {
    return NextResponse.next();
  }

  const session = request.auth;

  if (!session?.user || session.error === "RefreshAccessTokenError") {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("callbackUrl", pathname + request.nextUrl.search);
    return NextResponse.redirect(loginUrl);
  }

  // Check RBAC — default-deny on unknown routes or missing role config
  const routeKey = getRouteKey(pathname);
  const allowedRoles = routeKey === null ? undefined : ROLE_PERMISSIONS[routeKey];
  if (!allowedRoles) {
    return NextResponse.redirect(new URL("/unauthorized", request.url));
  }
  const userRole: string = session.user.role || "viewer";
  if (!allowedRoles.includes(userRole as AppRole)) {
    return NextResponse.redirect(new URL("/unauthorized", request.url));
  }

  return NextResponse.next();
});

export default async function middleware(request: NextRequest, event: NextFetchEvent) {
  const { pathname } = request.nextUrl;

  // Skip static assets and API routes
  if (pathname.startsWith("/_next") || pathname.startsWith("/api") || pathname.includes(".")) {
    return NextResponse.next();
  }

  // Wrapped in try/catch because next-auth beta can throw if session resolution
  // fails, which kills the entire middleware
  try {
    return await authorize(request, event);
  } catch (err) {
    console.warn("middleware.auth_failed", {
      pathname,
      err: err instanceof Error ? err.message : String(err),
    });
    // Auth failed — let the page render (login page handles its own redirect)
    return NextResponse.next();
  }
}

export const config = {
  matcher: ["/((?!_next|api|.*\\..*).*)"],
};
