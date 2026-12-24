import type { Metadata } from "next";
import { SessionProvider } from "next-auth/react";
import { Toaster } from "sonner";
import { SWRConfig } from "swr";
import { ThemeProvider } from "@email-hub/ui/components/theme-provider";
import { SESSION_POLL_SECONDS } from "@/auth";
import { SessionKeepAlive } from "@/components/session-keep-alive";
import "@email-hub/ui/globals.css";

export const metadata: Metadata = {
  title: "Centralised email development platform with AI-powered agents",
  description: "Centralised email development platform with AI-powered agents",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const swrConfig = { revalidateOnFocus: false, dedupingInterval: 5000 };

  return (
    <html lang="en" dir="ltr" suppressHydrationWarning>
      <body className="bg-surface text-foreground antialiased">
        <ThemeProvider attribute="class" defaultTheme="system" enableSystem>
          <SessionProvider>
            <SessionKeepAlive intervalSeconds={SESSION_POLL_SECONDS} />
            <SWRConfig value={swrConfig}>
              {children}
              <Toaster position="top-right" />
            </SWRConfig>
          </SessionProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
