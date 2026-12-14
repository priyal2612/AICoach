"use client";
// The candidate's profile: their stage (fresher or working), a resume, and what they've done. The AI Coach reads it
// to answer for this person; it never sees their name, email or phone.
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { friendly } from "@/shared/api/client";
import { Badge, Button, Card, ErrorNote, Field, Input, PageHead, TextArea } from "@/shared/components/ui";
import { type CareerStage, type Entry, emptyEntry, type Profile, profileApi, type Skill } from "./api";

export const profileKey = ["profile"] as const;

export function useProfile() {
  return useQuery({ queryKey: profileKey, queryFn: profileApi.get });
}

const STAGES: { value: Exclude<CareerStage, "">; title: string; text: string }[] = [
  { value: "fresher", title: "I'm a fresher", text: "Student or recent graduate, looking for my first job or internship." },
  { value: "experienced", title: "I'm working", text: "I have work experience and want to grow, switch or move up." },
];

const toSkills = (text: string, before: Skill[]): Skill[] => {
  const known = new Map(before.map((s) => [s.name.toLowerCase(), s]));
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean)
    .map((name) => known.get(name.toLowerCase()) ?? { name, level: "", evidence: "" });
};

// ---- resume -------------------------------------------------------------------------------------------------------
function ResumeBox({ profile, onChange }: { profile: Profile; onChange: (p: Profile, note: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function upload(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const r = await profileApi.uploadResume(file);
      const filled = r.filled.length ? ` Filled in: ${r.filled.map((f) => f.replace("_", " ")).join(", ")} - check them below.` : "";
      onChange(r.profile, `Read ${r.words} words and found ${r.skills_found.length} skills.${filled}`);
    } catch (e) {
      setError(friendly(e));
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <Card>
      <h2 className="mb-1 font-semibold">Resume</h2>
      <p className="mb-3 text-sm text-slate-600">
        Upload it and the Coach reads your roles, projects and skills from it. PDF, DOCX or TXT, up to 5 MB.
      </p>
      {profile.has_resume ? (
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="green">on file</Badge>
          <span className="text-sm">
            {profile.resume_name || "resume"} · {profile.resume_words} words
          </span>
          <Button variant="ghost" className="ml-auto" disabled={busy} onClick={() => input.current?.click()}>
            Replace
          </Button>
          <Button
            variant="danger"
            disabled={busy}
            onClick={() => profileApi.removeResume().then((p) => onChange(p, "Resume removed. What you entered below stays."), (e) => setError(friendly(e)))}
          >
            Remove
          </Button>
        </div>
      ) : (
        <button
          type="button"
          disabled={busy}
          onClick={() => input.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            upload(e.dataTransfer.files[0]);
          }}
          className="w-full rounded-lg border-2 border-dashed border-slate-300 px-4 py-8 text-sm text-slate-600 hover:border-indigo-400 hover:bg-indigo-50"
        >
          {busy ? "Reading your resume…" : "Drop your resume here, or click to choose a file"}
        </button>
      )}
      <input
        ref={input}
        type="file"
        aria-label="Resume file"
        accept=".pdf,.docx,.txt"
        className="hidden"
        onChange={(e) => upload(e.target.files?.[0])}
      />
      <ErrorNote error={error} />
    </Card>
  );
}

// ---- roles, internships, projects ---------------------------------------------------------------------------------
function Entries({
  label,
  items,
  onChange,
  orgLabel,
  dated = true,
  addLabel,
}: {
  label: string;
  items: Entry[];
  onChange: (items: Entry[]) => void;
  orgLabel: string;
  dated?: boolean;
  addLabel: string;
}) {
  const set = (i: number, patch: Partial<Entry>) => onChange(items.map((e, j) => (j === i ? { ...e, ...patch } : e)));
  return (
    <div>
      <p className="mb-2 text-sm font-medium text-slate-700">{label}</p>
      <div className="space-y-3">
        {items.map((e, i) => (
          <div key={i} className="rounded-lg border border-slate-200 p-3">
            <div className="grid gap-2 sm:grid-cols-2">
              <Input aria-label={`${label} ${i + 1} title`} placeholder="Title" value={e.title} onChange={(ev) => set(i, { title: ev.target.value })} />
              <Input aria-label={`${label} ${i + 1} ${orgLabel}`} placeholder={orgLabel} value={e.org} onChange={(ev) => set(i, { org: ev.target.value })} />
              {dated && (
                <>
                  <Input aria-label={`${label} ${i + 1} start`} placeholder="Start (e.g. Jun 2023)" value={e.start} onChange={(ev) => set(i, { start: ev.target.value })} />
                  <div className="flex items-center gap-2">
                    <Input
                      aria-label={`${label} ${i + 1} end`}
                      placeholder="End"
                      value={e.current ? "" : e.end}
                      disabled={e.current}
                      onChange={(ev) => set(i, { end: ev.target.value })}
                    />
                    <label className="flex shrink-0 items-center gap-1 text-xs text-slate-600">
                      <input type="checkbox" checked={e.current} onChange={(ev) => set(i, { current: ev.target.checked, end: "" })} /> now
                    </label>
                  </div>
                </>
              )}
            </div>
            <div className="mt-2">
              <TextArea
                aria-label={`${label} ${i + 1} what you did`}
                rows={2}
                placeholder="What you did and the result (e.g. built a REST API used by 300 people)"
                value={e.summary}
                onChange={(ev) => set(i, { summary: ev.target.value })}
              />
            </div>
            <button type="button" className="mt-1 text-xs text-rose-700 underline" onClick={() => onChange(items.filter((_, j) => j !== i))}>
              Remove
            </button>
          </div>
        ))}
      </div>
      <button type="button" className="mt-2 text-sm text-indigo-700 underline" onClick={() => onChange([...items, emptyEntry()])}>
        + {addLabel}
      </button>
    </div>
  );
}

// ---- the page -----------------------------------------------------------------------------------------------------
export function ProfilePage() {
  const qc = useQueryClient();
  const profile = useProfile();
  const [draft, setDraft] = useState<Profile | null>(null);
  const [skillsText, setSkillsText] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = (p: Profile) => {
    setDraft(p);
    setSkillsText(p.skills.map((s) => s.name).join(", "));
    qc.setQueryData(profileKey, p);
  };
  useEffect(() => {
    if (profile.data && !draft) load(profile.data);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile.data]);

  const save = useMutation({
    mutationFn: (p: Profile) => {
      const { has_resume: _h, resume_name: _n, resume_words: _w, plan: _p, complete: _c, ...body } = p;
      const clean = (list: Entry[]) => list.filter((e) => e.title.trim());
      return profileApi.save({ ...body, skills: toSkills(skillsText, p.skills), experience: clean(p.experience), projects: clean(p.projects) });
    },
    onSuccess: (p) => {
      load(p);
      setNote("Saved. The Coach uses this from your next message.");
      setError(null);
    },
    onError: (e) => setError(friendly(e)),
  });

  if (profile.isLoading || !draft) return <p className="text-sm text-slate-500">Loading your profile…</p>;
  if (profile.error) return <ErrorNote error={friendly(profile.error)} />;

  const set = (patch: Partial<Profile>) => setDraft({ ...draft, ...patch });
  const fresher = draft.career_stage === "fresher";
  const chosen = draft.career_stage !== "";

  return (
    <div className="max-w-3xl space-y-5">
      <PageHead
        title="Your profile"
        sub="The AI Coach reads this to give advice that fits you. It never sees your name, email or phone number."
      >
        {draft.complete && (
          <Link href="/coach" className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500">
            Chat with the AI Coach →
          </Link>
        )}
      </PageHead>

      <Card>
        <h2 className="mb-3 font-semibold">Where are you in your career?</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {STAGES.map((s) => (
            <button
              key={s.value}
              type="button"
              aria-pressed={draft.career_stage === s.value}
              onClick={() => set({ career_stage: s.value })}
              className={`rounded-xl border-2 p-4 text-left ${draft.career_stage === s.value ? "border-indigo-600 bg-indigo-50" : "border-slate-200 hover:border-indigo-300"}`}
            >
              <p className="font-medium">{s.title}</p>
              <p className="text-sm text-slate-600">{s.text}</p>
            </button>
          ))}
        </div>
      </Card>

      <ResumeBox
        profile={draft}
        onChange={(p, msg) => {
          load({ ...p, career_stage: draft.career_stage || p.career_stage });
          setNote(msg);
        }}
      />

      {chosen && (
        <Card>
          <h2 className="mb-3 font-semibold">{fresher ? "Your studies and projects" : "Your work"}</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Role you want next" hint={fresher ? "e.g. Backend Developer, Data Analyst" : "e.g. Senior Backend Engineer, Design Lead"}>
              <Input value={draft.target_role} onChange={(e) => set({ target_role: e.target.value })} />
            </Field>
            <Field label="City">
              <Input value={draft.location} onChange={(e) => set({ location: e.target.value })} />
            </Field>
            {fresher ? (
              <>
                <Field label="Degree and college" hint="e.g. B.Tech Computer Science, VIT">
                  <Input value={draft.education} onChange={(e) => set({ education: e.target.value })} />
                </Field>
                <Field label="Graduation year">
                  <Input
                    type="number"
                    min={1950}
                    max={2040}
                    value={draft.graduation_year ?? ""}
                    onChange={(e) => set({ graduation_year: e.target.value ? Number(e.target.value) : null })}
                  />
                </Field>
              </>
            ) : (
              <>
                <Field label="Current role">
                  <Input value={draft.current_role} onChange={(e) => set({ current_role: e.target.value })} />
                </Field>
                <Field label="Current company">
                  <Input value={draft.current_company} onChange={(e) => set({ current_company: e.target.value })} />
                </Field>
                <Field label="Years of experience">
                  <Input type="number" min={0} max={60} step={0.5} value={draft.years_experience} onChange={(e) => set({ years_experience: Number(e.target.value) })} />
                </Field>
                <Field label="Education">
                  <Input value={draft.education} onChange={(e) => set({ education: e.target.value })} />
                </Field>
              </>
            )}
          </div>
          <div className="mt-3">
            <Field label="Headline" hint="One line about you, e.g. Backend developer who loves clean APIs">
              <Input value={draft.headline} onChange={(e) => set({ headline: e.target.value })} />
            </Field>
          </div>
          <div className="mt-3">
            <Field label="Skills" hint="Separate with commas">
              <Input value={skillsText} onChange={(e) => setSkillsText(e.target.value)} placeholder="Python, SQL, Figma" />
            </Field>
          </div>
          <div className="mt-5 space-y-5">
            <Entries
              label={fresher ? "Internships" : "Work experience"}
              items={draft.experience}
              onChange={(experience) => set({ experience })}
              orgLabel="Company"
              addLabel={fresher ? "Add an internship" : "Add a role"}
            />
            <Entries
              label="Projects"
              items={draft.projects}
              onChange={(projects) => set({ projects })}
              orgLabel={fresher ? "College or course (optional)" : "Company or client (optional)"}
              dated={false}
              addLabel="Add a project"
            />
          </div>
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <Button disabled={save.isPending || !chosen} onClick={() => save.mutate(draft)}>
          {save.isPending ? "Saving…" : "Save profile"}
        </Button>
        {!chosen && <span className="text-sm text-slate-500">Pick fresher or working first.</span>}
        {note && <span className="text-sm text-emerald-700">{note}</span>}
        {draft.complete && (
          <Link href="/coach" className="text-sm text-indigo-700 underline">
            Chat with the AI Coach
          </Link>
        )}
      </div>
      <ErrorNote error={error} />
    </div>
  );
}
