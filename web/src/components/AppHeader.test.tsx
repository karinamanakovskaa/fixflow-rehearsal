import { describe, expect, it } from "vitest";

import { activeNavHref, navFor } from "./AppHeader";

describe("navigation by role (WEB-01)", () => {
  it("dispatcher and admin get the workspace; only the admin also gets the admin section (WEB-04)", () => {
    const workspace = ["/", "/requests", "/schedule", "/overdue", "/properties", "/reports"];
    expect(navFor("DISPATCHER").map((i) => i.href)).toEqual(workspace);
    expect(navFor("ADMIN").map((i) => i.href)).toEqual([...workspace, "/admin"]);
  });

  it("customer keeps the customer area; technician only the start page", () => {
    expect(navFor("CUSTOMER").map((i) => i.href)).toEqual(["/requests", "/requests/new"]);
    expect(navFor("TECHNICIAN").map((i) => i.href)).toEqual(["/"]);
  });

  it("marks the most specific item as current", () => {
    const staff = navFor("DISPATCHER");
    expect(activeNavHref(staff, "/")).toBe("/");
    expect(activeNavHref(staff, "/requests/abc")).toBe("/requests");
    expect(activeNavHref(staff, "/properties/p-1")).toBe("/properties");
    expect(activeNavHref(staff, "/assets/a-1")).toBe("/properties");
    expect(activeNavHref(navFor("CUSTOMER"), "/requests/new")).toBe("/requests/new");
    expect(activeNavHref(navFor("CUSTOMER"), "/requests/abc")).toBe("/requests");
  });
});
