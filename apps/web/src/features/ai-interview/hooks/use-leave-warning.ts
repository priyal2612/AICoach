"use client";
// While an interview runs: notice when the candidate switches to another tab or window, and warn them on return.
// Every interview gets the warning; recording the event for review is proctoring's job (use-proctoring.ts, consent).
import { useEffect, useState } from "react";

export function useLeaveWarning(active: boolean) {
  const [left, setLeft] = useState(0); // times they switched away
  const [showing, setShowing] = useState(false);

  useEffect(() => {
    if (!active) return;
    let away = false;
    const leave = () => {
      if (away) return; // a tab switch fires both events
      away = true;
      setLeft((n) => n + 1);
      setShowing(true);
    };
    const back = () => {
      away = false;
    };
    const onVisibility = () => (document.hidden ? leave() : back());
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("blur", leave);
    window.addEventListener("focus", back);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("blur", leave);
      window.removeEventListener("focus", back);
    };
  }, [active]);

  return { left, showing, dismiss: () => setShowing(false) };
}
