import Link from "next/link";

const TILES: [string, string, string][] = [
  ["/coach", "AI Coach", "Career guidance, roadmaps, interview preparation, resume checks and resume building - in one chat."],
  ["/interview", "AI Interview", "Mock interviews (typed, voice or video) and MCQ tests, in practice or assessment mode."],
];

export default function Home() {
  return (
    <div className="max-w-4xl">
      <h1 className="mb-2 text-3xl font-semibold text-slate-900">What are we working on today?</h1>
      <p className="mb-8 text-slate-600">Two separate tools: the Coach can set up an interview for you, or open AI Interview directly.</p>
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
