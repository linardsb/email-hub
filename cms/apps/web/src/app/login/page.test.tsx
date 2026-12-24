import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { signIn } from "next-auth/react";
import LoginPage from "./page";

const push = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));
vi.mock("next-auth/react", () => ({ signIn: vi.fn() }));

describe("LoginPage before its scripts load", () => {
  it("the server-rendered login form never submits credentials in the URL", () => {
    // The HTML the browser has before React attaches handleSubmit: a submit now is the browser's own.
    const served = document.createElement("div");
    served.innerHTML = renderToString(<LoginPage />);
    const form = served.querySelector("form");
    const submit = form?.querySelector('button[type="submit"]');

    // A GET submission puts the fields in the URL; a POST puts them in the request body.
    expect(form?.method).toBe("post");
    expect(submit?.hasAttribute("formmethod")).toBe(false);
  });
});

describe("LoginPage sign-in", () => {
  it("sends the user to the page middleware sent them from", async () => {
    window.history.pushState({}, "", "/login?callbackUrl=%2Fprojects");
    vi.mocked(signIn).mockResolvedValue({
      error: undefined,
      code: undefined,
      status: 200,
      ok: true,
      url: "http://localhost:3000/projects",
    });
    render(<LoginPage />);

    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "admin@x.test" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "dummy-pass" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign In" }));

    // Auth.js checks redirectTo against this site and returns the result as result.url.
    await waitFor(() => expect(push).toHaveBeenCalledWith("http://localhost:3000/projects"));
    expect(signIn).toHaveBeenCalledWith(
      "credentials",
      expect.objectContaining({ redirect: false, redirectTo: "/projects" }),
    );
  });
});
