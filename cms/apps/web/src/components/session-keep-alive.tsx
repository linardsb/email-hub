"use client";

import { useEffect } from "react";
import { getSession } from "next-auth/react";

/**
 * Renews the session cookie while a page stays open: each read refreshes it when it is
 * due (see SESSION_POLL_SECONDS in auth.ts). It must not change what the page believes
 * about the session, because SessionProvider takes one failed read as signed out. So the
 * result is ignored, and `broadcast: false` keeps the providers in every tab from re-reading.
 */
export function SessionKeepAlive({ intervalSeconds }: { intervalSeconds: number }) {
  useEffect(() => {
    const timer = setInterval(() => void getSession({ broadcast: false }), intervalSeconds * 1000);
    return () => clearInterval(timer);
  }, [intervalSeconds]);

  return null;
}
