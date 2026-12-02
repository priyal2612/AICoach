"use client";
// Consent-based proctoring signals: only for sessions configured with proctoring, which the candidate agreed to
// before starting. Browser events only (page hidden, focus lost, fullscreen left, paste/copy; camera, microphone and
// face count come from use-camera-proctoring) - the server turns them into review flags for a person, never a verdict.
//
// * Time away is measured: one "away" period runs from the moment the page is hidden or loses focus until it is
//   visible and focused again, and is sent as ONE signal with its duration - tab_hidden if the page was hidden at any
//   point (another tab, minimised), else window_blur (another window or app).
// * Signals are sent in small batches every few seconds, right away when the candidate comes back, and once more
//   (keepalive) when the interview ends or the page closes - so a switch near the end isn't lost.
import { useCallback, useEffect, useMemo, useRef } from "react";
import { interviewApi, type ProctoringSignal } from "../api/interview-api";

const BATCH_MS = 5000;
const MAX_BATCH = 100;

export type Proctoring = {
  /** Record a signal; `duration_ms` for things that last (camera off, no face visible). */
  report: (kind: string, duration_ms?: number) => void;
  /** Send what is queued now (keepalive: the page may be closing). */
  flush: (keepalive?: boolean) => void;
};

/** Where batches go; default: this interview session's proctoring endpoint. Keep it stable (useCallback). */
export type SendSignals = (batch: ProctoringSignal[], keepalive: boolean) => Promise<unknown>;

export function useProctoring(sessionId: string, enabled: boolean, send?: SendSignals): Proctoring {
  const queue = useRef<ProctoringSignal[]>([]);

  const report = useCallback((kind: string, duration_ms = 0) => {
    if (!enabled) return;
    queue.current.push({ kind, at: new Date().toISOString(), duration_ms: Math.max(0, Math.round(duration_ms)) });
  }, [enabled]);

  const flush = useCallback((keepalive = false) => {
    while (queue.current.length) {
      const batch = queue.current.splice(0, MAX_BATCH);
      (send ? send(batch, keepalive) : interviewApi.proctoringEvents(sessionId, batch, keepalive)).catch(() => {
        if (!keepalive) queue.current.unshift(...batch); // retried with the next batch
      });
    }
  }, [sessionId, send]);

  useEffect(() => {
    if (!enabled) return;
    let awayAt = 0;
    let wasHidden = false;
    const leave = () => {
      if (!awayAt) awayAt = Date.now();
      if (document.hidden) wasHidden = true;
    };
    const closeAway = () => {
      if (!awayAt) return false;
      report(wasHidden ? "tab_hidden" : "window_blur", Date.now() - awayAt);
      awayAt = 0;
      wasHidden = false;
      return true;
    };
    const back = () => {
      if (!document.hidden && document.hasFocus() && closeAway()) flush();
    };
    const onVisibility = () => (document.hidden ? leave() : back());
    const onFullscreen = () => !document.fullscreenElement && report("fullscreen_exit");
    const onPaste = () => report("paste");
    const onCopy = () => report("copy");
    const onPageHide = () => {
      closeAway();
      flush(true);
    };
    if (document.hidden || !document.hasFocus()) leave(); // already away when the interview starts
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", leave);
    window.addEventListener("focus", back);
    document.addEventListener("fullscreenchange", onFullscreen);
    document.addEventListener("paste", onPaste);
    document.addEventListener("copy", onCopy);
    window.addEventListener("pagehide", onPageHide);
    const timer = window.setInterval(() => flush(), BATCH_MS);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", leave);
      window.removeEventListener("focus", back);
      document.removeEventListener("fullscreenchange", onFullscreen);
      document.removeEventListener("paste", onPaste);
      document.removeEventListener("copy", onCopy);
      window.removeEventListener("pagehide", onPageHide);
      window.clearInterval(timer);
      closeAway(); // the interview ended (or the page changed) while away: keep that period
      flush(true); // the last batch: the session is already ending, the server accepts it for a short while
    };
  }, [enabled, flush, report]);

  return useMemo(() => ({ report, flush }), [report, flush]); // stable: other hooks depend on it
}
