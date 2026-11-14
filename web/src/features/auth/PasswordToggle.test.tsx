import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { makeMe, membership, renderWithSession } from "@/test/utils";

import { LoginForm } from "./LoginForm";
import { SessionExpiredDialog } from "./SessionExpiredDialog";

async function toggles(passwordLabel: RegExp) {
  const user = userEvent.setup();
  const input = screen.getByLabelText(passwordLabel);
  await user.type(input, "demo-pass-2026");
  expect(input).toHaveAttribute("type", "password");

  const show = screen.getByRole("button", { name: "Show password" });
  expect(show).toHaveAttribute("aria-pressed", "false");
  await user.click(show);
  expect(input).toHaveAttribute("type", "text");
  expect(input).toHaveValue("demo-pass-2026");

  const hide = screen.getByRole("button", { name: "Hide password" });
  expect(hide).toHaveAttribute("aria-pressed", "true");
  await user.click(hide);
  expect(input).toHaveAttribute("type", "password");
}

describe("show/hide password", () => {
  it("works on the sign-in form and does not submit the form", async () => {
    const onSuccess = vi.fn();
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<LoginForm onSuccess={onSuccess} />, { status: "anonymous", me: null, membership: null, orgId: null });
    await toggles(/^Password/);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onSuccess).not.toHaveBeenCalled();
  });

  it("works in the session-expired dialog", async () => {
    const m = membership("CUSTOMER");
    renderWithSession(<SessionExpiredDialog />, { sessionExpired: true, me: makeMe([m]) });
    expect(screen.getByText("Your session has ended")).toBeInTheDocument();
    await toggles(/^Password/);
  });
});
