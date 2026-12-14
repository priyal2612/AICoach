import Link from "next/link";

const TILES: [string, string, string][] = [
  ["/profile", "My profile", "Fresher or working? Upload your resume so the Coach answers for you, not in general."],
  ["/coach", "AI Coach", "Career guidance, roadmaps, interview preparation, resume checks and resume building - in one chat."],
  ["/coach/roadmaps", "Roadmaps", "Step-by-step learning plans for a skill, role or certification, with curated resources."],
  ["/coach/resume", "Resume", "Check your resume against a role or job description, or build an improved one."],
];

export default function Home() {
  return (
    <div className="max-w-4xl">
      <h1 className="mb-2 text-3xl font-semibold text-slate-900">What are we working on today?</h1>
      <p className="mb-8 text-slate-600">Ask the Coach for a mock interview and it sets one up for you in AI Interview.</p>
      <div className="grid gap-4 sm:grid-cols-2">
        {TILES.map(([href, title, text]) => (
          <Link key={href} href={href} className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm hover:border-indigo-300">
            <h2 className="mb-1 text-lg font-semibold text-indigo-700">{title}</h2>
            <p className="text-sm text-slate-600">{text}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
