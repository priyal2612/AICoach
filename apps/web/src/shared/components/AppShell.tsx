"use client";
// The frame both features share: a collapsible sidebar (AI Coach, AI Interview). Collapsed, it is a narrow rail of
// icons (labels as tooltips); the choice is remembered in this browser. The POC has no sign-in: everyone is the guest.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

const COLLAPSED_KEY = "career-ai.sidebar-collapsed";

// 24x24 outline icons (one path each)
const ICON: Record<string, string> = {
  chat: "M7 8h10M7 12h6m-9 8 3.5-3.5H19a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v8.5a2 2 0 0 0 2 2h0V20Z",
  map: "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2Zm0 0v14m6-12v14",
  qna: "M9.1 9a3 3 0 1 1 4.2 2.7c-.8.4-1.3 1.2-1.3 2.1V15m0 3h.01M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z",
  resume: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Zm0 0v5h5M9 13h6m-6 4h6",
  interview: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Zm7 9a7 7 0 0 1-14 0m7 7v3",
};

const NAV: { group: string; href: string; label: string; icon: string; exact?: boolean }[] = [
  { group: "AI Coach", href: "/coach", label: "Chat", icon: "chat", exact: true },
  { group: "AI Coach", href: "/coach/roadmaps", label: "Roadmaps", icon: "map" },
  { group: "AI Coach", href: "/coach/qna", label: "Interview Q&A", icon: "qna" },
  { group: "AI Coach", href: "/coach/resume", label: "Resume", icon: "resume" },
  { group: "AI Interview", href: "/interview", label: "Interviews", icon: "interview", exact: true },
  { group: "AI Interview", href: "/interview/review", label: "Proctoring reviews", icon: "resume" },
  { group: "AI Interview", href: "/poc/sarvam-interview", label: "Sarvam agent (POC)", icon: "interview" },
];

function Icon({ name, className = "h-5 w-5" }: { name: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
      strokeLinejoin="round" className={`shrink-0 ${className}`} aria-hidden="true">
      <path d={ICON[name]} />
    </svg>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => {
    setCollapsed(window.localStorage.getItem(COLLAPSED_KEY) === "1");
  }, []);
  const toggle = () =>
    setCollapsed((c) => {
      window.localStorage.setItem(COLLAPSED_KEY, c ? "0" : "1");
      return !c;
    });
  const active = (n: (typeof NAV)[number]) =>
    n.exact ? path === n.href || (n.href === "/interview" && path.startsWith("/interview/sessions")) : path.startsWith(n.href);

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside
        className={`sticky top-0 flex h-screen shrink-0 flex-col border-r border-slate-200 bg-white py-4 transition-[width] duration-200 ${collapsed ? "w-16 px-2" : "w-56 px-4"}`}
      >
        <div className={`mb-6 flex items-center ${collapsed ? "justify-center" : "justify-between gap-2"}`}>
          {!collapsed && (
            <Link href="/" className="text-lg font-semibold leading-tight text-indigo-700">
              KonnectNXT Career AI
            </Link>
          )}
          <button type="button" onClick={toggle} aria-expanded={!collapsed}
            aria-label={collapsed ? "Expand the sidebar" : "Collapse the sidebar"}
            title={collapsed ? "Expand" : "Collapse"}
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-700">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round"
              strokeLinejoin="round" className="h-5 w-5" aria-hidden="true">
              <path d={collapsed ? "M4 6h16M4 12h16M4 18h16" : "M15 18l-6-6 6-6"} />
            </svg>
          </button>
        </div>
        {["AI Coach", "AI Interview"].map((group) => (
          <nav key={group} className="mb-5" aria-label={group}>
            {collapsed ? <hr className="mx-2 mb-2 border-slate-200" />
              : <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">{group}</p>}
            {NAV.filter((n) => n.group === group).map((n) => (
              <Link
                key={n.href}
                href={n.href}
                title={collapsed ? n.label : undefined}
                aria-label={collapsed ? n.label : undefined}
                aria-current={active(n) ? "page" : undefined}
                className={`flex items-center gap-2.5 rounded-md py-1.5 text-sm ${collapsed ? "justify-center px-0" : "px-2"} ${active(n) ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-700 hover:bg-slate-100"}`}
              >
                <Icon name={n.icon} className={collapsed ? "h-5 w-5" : "h-4 w-4"} />
                {!collapsed && n.label}
              </Link>
            ))}
          </nav>
        ))}
        <p className={`mt-auto text-xs text-slate-500 ${collapsed ? "text-center" : ""}`} title="Guest (POC - no sign-in)">
          {collapsed ? "Guest" : "Guest (POC - no sign-in)"}
        </p>
      </aside>
      <main className="min-w-0 flex-1 p-8">{children}</main>
    </div>
  );
}
