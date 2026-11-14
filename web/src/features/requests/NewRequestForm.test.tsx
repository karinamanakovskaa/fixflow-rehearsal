import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { jsonResponse, renderWithSession, routeFetch } from "@/test/utils";

import { DRAFT_KEY, NewRequestForm } from "./NewRequestForm";

const push = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push, replace: vi.fn() }),
  usePathname: () => "/requests/new",
}));

const PROPERTY = {
  id: "p-1",
  name: "Tunduk Business Center",
  address: "1 Chui Ave",
  access_instructions: "",
  is_active: true,
};
const CATEGORY = { id: "c-1", name: "Plumbing repair", description: "", default_duration_minutes: 90 };

function page<T>(items: T[]) {
  return { items, total: items.length, limit: 100, offset: 0 };
}

function baseRoutes() {
  return {
    "GET /properties": () => jsonResponse(200, page([PROPERTY])),
    "GET /categories": () => jsonResponse(200, page([CATEGORY])),
    "GET /assets": () => jsonResponse(200, page([])),
  };
}

function png(name: string): File {
  return new File([new Uint8Array([137, 80, 78, 71])], name, { type: "image/png" });
}

async function fillValid(user: ReturnType<typeof userEvent.setup>) {
  await user.type(screen.getByLabelText(/Title/), "Kitchen tap is leaking");
  await user.type(screen.getByLabelText(/What happened/), "Water drips from the kitchen tap all day long.");
  await screen.findByRole("option", { name: /Tunduk Business Center/ });
  await user.selectOptions(screen.getByLabelText(/Property/), "p-1");
  await screen.findByRole("option", { name: "Plumbing repair" });
  await user.selectOptions(screen.getByLabelText(/Category/), "c-1");
}

function postCalls(fetchMock: ReturnType<typeof vi.fn>) {
  return fetchMock.mock.calls.filter(
    ([url, init]) => String(url).endsWith("/api/v1/requests") && (init as RequestInit)?.method === "POST",
  );
}

describe("NewRequestForm", () => {
  beforeEach(() => {
    window.sessionStorage.removeItem(DRAFT_KEY);
    push.mockClear();
  });

  it("shows every required-field error and sends nothing", async () => {
    const fetchMock = vi.fn(routeFetch(baseRoutes()));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderWithSession(<NewRequestForm />);

    await user.click(screen.getByRole("button", { name: "Submit request" }));

    expect(await screen.findByText("Title must be at least 5 characters")).toBeInTheDocument();
    expect(screen.getByText("Description must be at least 20 characters")).toBeInTheDocument();
    const alerts = screen.getAllByRole("alert").map((a) => a.textContent);
    expect(alerts).toEqual(expect.arrayContaining(["Choose a property", "Choose a category"]));
    expect(screen.getByLabelText(/Title/)).toHaveAttribute("aria-invalid", "true");
    expect(postCalls(fetchMock)).toHaveLength(0);
  });

  it("checks lengths after trimming spaces, like the server", async () => {
    vi.stubGlobal("fetch", vi.fn(routeFetch(baseRoutes())));
    const user = userEvent.setup();
    renderWithSession(<NewRequestForm />);

    await user.type(screen.getByLabelText(/Title/), "  Tap   ");
    await user.type(screen.getByLabelText(/What happened/), "Too short");
    await user.click(screen.getByRole("button", { name: "Submit request" }));

    expect(await screen.findByText("Title must be at least 5 characters")).toBeInTheDocument();
    expect(screen.getByText("Description must be at least 20 characters")).toBeInTheDocument();
  });

  it("accepts at most three photos", async () => {
    vi.stubGlobal("fetch", vi.fn(routeFetch(baseRoutes())));
    const user = userEvent.setup();
    renderWithSession(<NewRequestForm />);

    await user.upload(screen.getByLabelText(/Add photos/), [
      png("1.png"),
      png("2.png"),
      png("3.png"),
      png("4.png"),
    ]);

    expect(screen.getAllByRole("button", { name: /Remove photo/ })).toHaveLength(3);
    expect(screen.queryByRole("button", { name: "Remove photo 4.png" })).not.toBeInTheDocument();
    expect(screen.getByLabelText(/Add photos/)).toBeDisabled();
  });

  it("sends the request once even after a double click", async () => {
    let release: (r: Response) => void = () => {};
    const routes = {
      ...baseRoutes(),
      "POST /requests": () =>
        new Promise<Response>((resolve) => {
          release = resolve;
        }),
    };
    const fetchMock = vi.fn(routeFetch(routes));
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    renderWithSession(<NewRequestForm />);
    await fillValid(user);

    const submit = screen.getByRole("button", { name: "Submit request" });
    await user.dblClick(submit);
    await user.click(submit);

    await waitFor(() => expect(postCalls(fetchMock)).toHaveLength(1));
    expect(screen.getByRole("button", { name: "Submitting…" })).toBeDisabled();

    release(jsonResponse(201, { id: "r-1" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/requests/r-1"));
    expect(postCalls(fetchMock)).toHaveLength(1);
    const body = JSON.parse(String((postCalls(fetchMock)[0][1] as RequestInit).body));
    expect(body).toMatchObject({
      title: "Kitchen tap is leaking",
      property_id: "p-1",
      category_id: "c-1",
      asset_id: null,
    });
  });

  it("shows a server validation error next to its field", async () => {
    const routes = {
      ...baseRoutes(),
      "POST /requests": () =>
        jsonResponse(422, {
          error: {
            code: "VALIDATION_ERROR",
            message: "Request validation failed",
            details: { errors: [{ loc: ["body", "title"], msg: "Title is already used by an open request" }] },
          },
        }),
    };
    vi.stubGlobal("fetch", vi.fn(routeFetch(routes)));
    const user = userEvent.setup();
    renderWithSession(<NewRequestForm />);
    await fillValid(user);
    await user.click(screen.getByRole("button", { name: "Submit request" }));

    expect(await screen.findByText("Title is already used by an open request")).toBeInTheDocument();
    expect(screen.getByLabelText(/Title/)).toHaveAttribute("aria-invalid", "true");
    expect(push).not.toHaveBeenCalled();
  });

  it("keeps the typed text as a draft", async () => {
    vi.stubGlobal("fetch", vi.fn(routeFetch(baseRoutes())));
    const user = userEvent.setup();
    const first = renderWithSession(<NewRequestForm />);
    await user.type(screen.getByLabelText(/Title/), "Broken window");
    first.unmount();

    renderWithSession(<NewRequestForm />);
    await waitFor(() => expect(screen.getByLabelText(/Title/)).toHaveValue("Broken window"));
  });

  it("a half-typed preferred time blocks sending instead of being dropped", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(routeFetch(baseRoutes()));
    vi.stubGlobal("fetch", fetchMock);
    renderWithSession(<NewRequestForm />);
    await fillValid(user);
    await user.type(screen.getByLabelText(/Preferred time: from/), "251126");
    await user.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findByText("Enter a valid date (dd.mm.yy) and time (HH:MM)")).toBeInTheDocument();
    expect(postCalls(fetchMock)).toHaveLength(0);
  });
});
