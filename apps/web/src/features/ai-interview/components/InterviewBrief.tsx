// Shown before the interview starts: how to come across well, plus what to expect for this interview's format.
import type { InterviewConfig } from "../api/interview-api";

const GENERAL: [string, string][] = [
  ["Sit up and settle in", "Sit straight in a quiet, well-lit place. Keep water nearby and your phone on silent."],
  ["Sound confident", "Speak clearly and at a steady pace. A short pause to think is fine - it reads as thoughtful."],
  ["Be real", "Talk about what you actually did. If you don't know something, say so honestly and explain how you'd find out."],
  ["Go point to point", "Answer the question asked. Lead with the main point, then the how and the result - ideally with a number."],
  ["Use examples", "For experience questions, walk through the situation, what you did, and what changed because of it."],
  ["Don't be nervous", "This is practice for you. Take a breath before each answer; you can ask for the question to be repeated."],
  ["Stay serious", "Keep it professional - joking around or off-topic answers get a warning and the question asked again."],
];

function formatTips(c: InterviewConfig): string[] {
  const tips: string[] = [];
  if (c.interaction_channel === "video") {
    tips.push("Keep your face centred in the camera and look at the screen, not away. Headphones stop the interviewer's voice echoing.");
  }
  if (c.interaction_channel !== "text") {
    tips.push("Speak once the interviewer finishes. Say \"let me think\" if you need a moment, or \"can you repeat that?\".");
  }
  if (c.interaction_channel === "text") tips.push("Type full answers - a few clear sentences beat one word or a long essay.");
  tips.push("Stay on this tab until you finish: switching tabs or windows is noted.");
  tips.push(c.open_ended
    ? "There's no fixed number of questions - the interview continues until you press End. Your report is ready after that."
    : "The interview ends by itself after the last question, or press End at any time for your report.");
  return tips;
}

export function InterviewBrief({ config }: { config: InterviewConfig }) {
  return (
    <section aria-label="Before you begin" className="mb-4 rounded-xl border border-indigo-200 bg-indigo-50 p-5">
      <h2 className="mb-1 text-base font-semibold text-indigo-800">Before you begin - how to give a great interview</h2>
      <p className="mb-4 text-sm text-slate-600">A minute of preparation makes a real difference. Read these, then press Start when you're ready.</p>
      <ul className="grid gap-3 sm:grid-cols-2">
        {GENERAL.map(([title, text]) => (
          <li key={title} className="text-sm">
            <span className="font-medium text-slate-800">{title}.</span> <span className="text-slate-600">{text}</span>
          </li>
        ))}
      </ul>
      <h3 className="mb-1 mt-4 text-sm font-semibold text-slate-800">For this interview</h3>
      <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
        {formatTips(config).map((t) => <li key={t}>{t}</li>)}
      </ul>
    </section>
  );
}
