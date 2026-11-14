import { QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_EXPIRED_EVENT } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { ORG_A, testQueryClient } from "@/test/utils";

import { useLiveEvents } from "./useLiveEvents";

/** A controllable stand-in for the browser's EventSource. */
class FakeEventSource {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSED = 2;
  static instances: FakeEventSource[] = [];
  readyState = FakeEventSource.CONNECTING;
  onerror: (() => void) | null = null;
  closed = false;
  private listeners = new Map<string, Array<() => void>>();

  constructor(
    public url: string,
    public init?: EventSourceInit,
  ) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, fn: () => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn]);
  }

  emit(type: string) {
    this.readyState = FakeEventSource.OPEN;
    for (const fn of this.listeners.get(type) ?? []) fn();
  }

  fail(closed: boolean) {
    this.readyState = closed ? FakeEventSource.CLOSED : FakeEventSource.CONNECTING;
    this.onerror?.();
  }

  close() {
    this.closed = true;
    this.readyState = FakeEventSource.CLOSED;
  }
}

function setup() {
  const client = testQueryClient();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const hook = renderHook(() => useLiveEvents(ORG_A, true), { wrapper });
  const keys = () => invalidate.mock.calls.map(([f]) => JSON.stringify(f?.queryKey));
  return { hook, invalidate, keys };
}

const ORG_KEY = JSON.stringify(queryKeys.org(ORG_A));

describe("useLiveEvents (API-06, WEB-08)", () => {
  beforeEach(() => {
    FakeEventSource.instances = [];
    vi.useFakeTimers();
    vi.stubGlobal("EventSource", FakeEventSource);
  });
  afterEach(() => vi.useRealTimers());

  it("opens one stream per org with credentials and refetches everything on ready", () => {
    const { hook, keys } = setup();
    const source = FakeEventSource.instances[0];
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(source.url).toContain(`org_id=${ORG_A}`);
    expect(source.init?.withCredentials).toBe(true);
    expect(hook.result.current).toBe("connecting");

    act(() => source.emit("ready"));
    expect(hook.result.current).toBe("live");
    expect(keys()).toEqual([ORG_KEY]);
  });

  it("after the browser reconnects by itself, the next ready refetches the canonical state again", () => {
    const { hook, keys } = setup();
    const source = FakeEventSource.instances[0];
    act(() => source.emit("ready"));
    act(() => source.fail(false));
    expect(hook.result.current).toBe("reconnecting");
    act(() => source.emit("ready"));
    expect(hook.result.current).toBe("live");
    expect(keys().filter((k) => k === ORG_KEY)).toHaveLength(2);
  });

  it("when the browser gives up, it opens a new stream later and refetches on its ready", () => {
    const { hook, keys } = setup();
    const first = FakeEventSource.instances[0];
    act(() => first.emit("ready"));
    act(() => first.fail(true));
    expect(hook.result.current).toBe("reconnecting");
    act(() => {
      vi.advanceTimersByTime(10_000);
    });
    expect(first.closed).toBe(true);
    expect(FakeEventSource.instances).toHaveLength(2);
    act(() => FakeEventSource.instances[1].emit("resync"));
    expect(hook.result.current).toBe("live");
    expect(keys().filter((k) => k === ORG_KEY)).toHaveLength(2);
  });

  it("request.changed refreshes request views and reports, not the whole org", () => {
    const { keys } = setup();
    act(() => FakeEventSource.instances[0].emit("request.changed"));
    expect(keys()).toEqual(
      expect.arrayContaining([
        JSON.stringify(queryKeys.requests(ORG_A)),
        JSON.stringify(queryKeys.candidatesAll(ORG_A)),
        JSON.stringify(queryKeys.reports(ORG_A)),
      ]),
    );
    expect(keys()).not.toContain(ORG_KEY);
  });

  it("session_ended closes the stream and asks to sign in again", () => {
    const expired = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, expired);
    const { hook } = setup();
    const source = FakeEventSource.instances[0];
    act(() => source.emit("session_ended"));
    expect(source.closed).toBe(true);
    expect(hook.result.current).toBe("off");
    expect(expired).toHaveBeenCalledTimes(1);
    window.removeEventListener(SESSION_EXPIRED_EVENT, expired);
  });
});
