"use client";
// What the Coach knows about the candidate, shown above the chat: a nudge to set up a profile when there's little to
// go on, or a one-line summary of what it is using, with a link to edit it.
import Link from "next/link";
import { Badge } from "@/shared/components/ui";
import type { Profile } from "./api";
import { useProfile } from "./ProfilePage";

export function summary(p: Profile): string {
  const parts =
    p.career_stage === "fresher"
      ? ["Fresher", p.education, p.graduation_year ? `class of ${p.graduation_year}` : ""]
      : [p.current_role && p.current_company ? `${p.current_role} at ${p.current_company}` : p.current_role, p.years_experience ? `${p.years_experience} yrs` : ""];
  if (p.target_role) parts.push(`aiming for ${p.target_role}`);
  return parts.filter(Boolean).join(" · ");
}

export function ProfileStatus() {
  const { data: p } = useProfile();
  if (!p) return null;
  if (!p.complete) {
    return (
      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3">
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-amber-900">Tell the Coach about you</p>
          <p className="text-sm text-amber-800">
            Pick fresher or working and upload your resume - answers will be about your own background, not general advice.
          </p>
        </div>
        <Link href="/profile" className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500">
          Set up my profile
        </Link>
      </div>
    );
  }
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2 text-sm text-slate-600">
      <span>Answers use your profile:</span>
      <span className="font-medium text-slate-800">{summary(p)}</span>
      {p.has_resume && <Badge tone="green">resume</Badge>}
      <Link href="/profile" className="text-indigo-700 underline">
        Edit
      </Link>
    </div>
  );
}
