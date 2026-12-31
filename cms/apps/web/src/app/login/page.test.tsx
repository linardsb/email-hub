import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { getProviders, signIn } from "next-auth/react";
import LoginPage from "./page";

const push = vi.hoisted(() => vi.fn());

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, refresh: vi.fn() }),
}));
vi.mock("next-auth/react", () => ({ getProviders: vi.fn(), signIn: vi.fn() }));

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
    // Disabled, so a click this early does not reload the page with empty fields.
    expect(submit?.hasAttribute("disabled")).toBe(true);
  });
});

function submitLogin() {
  render(<LoginPage />);
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "admin@x.test" } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "dummy-pass" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign In" }));
}

describe("LoginPage sign-in", () => {
  beforeEach(() => {
    push.mockClear();
    vi.mocked(getProviders).mockResolvedValue(
      {} as NonNullable<Awaited<ReturnType<typeof getProviders>>>,
    );
  });

  // Auth.js limits redirectTo to this site and returns it on its own origin (AUTH_URL),
  // which can differ from the address the user opened. Only the path is pushed.
  it.each([
    ["http://auth.example/projects", "/projects"],
    ["http://auth.example//evil.example/x?a=1#b", "/evil.example/x?a=1#b"],
  ])("sends the user to the path of %s", async (url, path) => {
    window.history.pushState({}, "", "/login?callbackUrl=%2Fprojects");
    vi.mocked(signIn).mockResolvedValue({
      error: undefined,
      code: undefined,
      status: 200,
      ok: true,
      url,
    });
    submitLogin();

    await waitFor(() => expect(push).toHaveBeenLastCalledWith(path));
    expect(signIn).toHaveBeenCalledWith(
      "credentials",
      expect.objectContaining({ redirect: false, redirectTo: "/projects" }),
    );
  });

  it.each([
    ["CredentialsSignin", "Invalid email or password"],
    ["MissingCSRF", "Sign-in failed. Please try again."],
  ])("on %s shows: %s", async (error, message) => {
    vi.mocked(signIn).mockResolvedValue({
      error,
      code: undefined,
      status: 200,
      ok: true,
      url: null,
    });
    submitLogin();

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });

  it("says to try again when signIn rejects", async () => {
    vi.mocked(signIn).mockRejectedValue(new TypeError("Failed to fetch"));
    submitLogin();

    expect(await screen.findByText("Sign-in failed. Please try again.")).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });

  // signIn() would leave for Auth.js's error page itself; here it never settles.
  it("stays on the page and says to try again when the providers cannot be read", async () => {
    vi.mocked(getProviders).mockResolvedValue(null);
    vi.mocked(signIn)
      .mockClear()
      .mockReturnValue(new Promise(() => {}));
    submitLogin();

    expect(await screen.findByText("Sign-in failed. Please try again.")).toBeInTheDocument();
    expect(signIn).not.toHaveBeenCalled();
    expect(push).not.toHaveBeenCalled();
  });
});
