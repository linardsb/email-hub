import { describe, it, expect, vi } from "vitest";
import { renderToString } from "react-dom/server";
import LoginPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
}));
vi.mock("next-auth/react", () => ({ signIn: vi.fn() }));

describe("LoginPage before its scripts load", () => {
  it("the server-rendered login form never submits credentials in the URL", () => {
    // The HTML the browser has before React attaches handleSubmit: a submit now is the browser's own.
    document.body.innerHTML = renderToString(<LoginPage />);
    const form = document.querySelector("form");
    const submit = form?.querySelector('button[type="submit"]');

    // A GET submission puts the fields in the URL; a POST puts them in the request body.
    expect(form?.method).toBe("post");
    expect(submit?.hasAttribute("formmethod")).toBe(false);
  });
});
