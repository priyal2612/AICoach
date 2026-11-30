import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { interviewApi } from "../api/interview-api";
import { useProctoring } from "./use-proctoring";

let focused = true;

beforeEach(() => {
  vi.useFakeTimers();
  focused = true;
  vi.spyOn(document, "hasFocus").mockImplementation(() => focused);
  vi.spyOn(interviewApi, "proctoringEvents").mockResolvedValue({ stored: 1, flags: 0 });
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const sent = () => vi.mocked(interviewApi.proctoringEvents).mock.calls.flatMap(([, events]) => events);

function switchWindow(ms: number) {
  focused = false;
  window.dispatchEvent(new Event("blur"));
  vi.advanceTimersByTime(ms);
  focused = true;
  window.dispatchEvent(new Event("focus"));
}

describe("proctoring signals", () => {
  it("sends one window switch with how long it lasted, as soon as the candidate is back", () => {
    renderHook(() => useProctoring("s1", true));
    act(() => switchWindow(12_000));
    expect(sent()).toEqual([expect.objectContaining({ kind: "window_blur", duration_ms: 12_000 })]);
  });

  it("sends a switch still going on when the interview ends, with keepalive", () => {
    const { unmount } = renderHook(() => useProctoring("s1", true));
    act(() => {
      focused = false;
      window.dispatchEvent(new Event("blur"));
      vi.advanceTimersByTime(3_000); // the interview completes meanwhile and the room closes
    });
    unmount();
    const [, events, keepalive] = vi.mocked(interviewApi.proctoringEvents).mock.calls.at(-1)!;
    expect(events).toEqual([expect.objectContaining({ kind: "window_blur", duration_ms: 3_000 })]);
    expect(keepalive).toBe(true);
  });

  it("reports a hidden tab as tab_hidden, once", () => {
    renderHook(() => useProctoring("s1", true));
    act(() => {
      Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
      focused = false;
      document.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("blur"));
      vi.advanceTimersByTime(5_000);
      Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
      focused = true;
      document.dispatchEvent(new Event("visibilitychange"));
      window.dispatchEvent(new Event("focus"));
    });
    expect(sent()).toEqual([expect.objectContaining({ kind: "tab_hidden", duration_ms: 5_000 })]);
  });

  it("collects nothing without proctoring", () => {
    const { unmount } = renderHook(() => useProctoring("s1", false));
    act(() => switchWindow(12_000));
    unmount();
    expect(sent()).toEqual([]);
  });
});
