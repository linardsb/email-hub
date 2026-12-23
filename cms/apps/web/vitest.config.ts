import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
    // next-auth imports "next/server" without an extension, which Node ESM cannot resolve.
    server: { deps: { inline: ["next-auth"] } },
  },
  resolve: {
    alias: {
      "@/auth": path.resolve(__dirname, "./auth"),
      "@": path.resolve(__dirname, "./src"),
    },
  },
});
