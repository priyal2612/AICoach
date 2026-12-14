"use client";
// The Coach chat: one conversation at a time, each reply with its cards. The router decides which capabilities
// run; an interview is only created after the candidate confirms on its card.
import { useEffect, useRef, useState } from "react";
import { ProfileStatus, useProfile } from "@/features/profile";
import { friendly } from "@/shared/api/client";
import { Badge, Button, ErrorNote, Markdown, PageHead, TextArea } from "@/shared/components/ui";
import { coachApi } from "../api/coach-api";
import { MessageCards } from "../components/MessageCards";
import { useConversation, useConversations, useDecideLaunch, useSendMessage } from "../hooks/use-coach";

const STARTERS = {
  fresher: [
    "How do I get my first job with my projects?",
    "Which internships should I apply for?",
    "Make me a 3-month plan to be job-ready",
    "Review my resume for an entry-level role",
    "Give me interview questions for freshers in my field",
    "Conduct a mock interview for an entry-level role",
  ],
  experienced: [
    "What should I highlight from my experience for my next role?",
    "Make a plan to get to the next level",
    "Ask for a referral at a company I want to join",
    "Run a stakeholder pushback drill",
    "What should I be paid in my target role?",
    "Review my resume and conduct a mock interview",
  ],
  "": [
    "Make a plan to become a Design Lead",
    "Make me a roadmap to learn SQL, 5 hours a week",
    "Ask for a referral at Swiggy for Lead Product Designer",
    "Run a stakeholder pushback drill",
    "Give me a one-page design critique doc template",
    "Review my resume and conduct a backend mock interview",
  ],
};

export function CoachChatPage() {
  const conversations = useConversations();
  const profile = useProfile();
  const starters = STARTERS[profile.data?.career_stage ?? ""];
  const [id, setId] = useState<string | null>(null);
  const convo = useConversation(id);
  const send = useSendMessage();
  const decide = useDecideLaunch(id);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!id && conversations.data?.length) setId(conversations.data[0].id);
  }, [id, conversations.data]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [convo.data?.messages.length]);

  async function submit(message: string) {
    if (!message.trim()) return;
    setError(null);
    let target = id;
    try {
      if (!target) {
        target = (await coachApi.createConversation()).id;
        setId(target);
      }
      setText("");
      await send.mutateAsync({ id: target, text: message });
    } catch (e) {
      setError(friendly(e));
      setText(message);
    }
  }

  async function newChat() {
    const c = await coachApi.createConversation();
    await conversations.refetch();
    setId(c.id);
  }

  const messages = convo.data?.messages ?? [];
  return (
    <div className="flex gap-6">
      <section className="min-w-0 flex-1">
        <PageHead title="AI Coach" sub="Career guidance, multi-week plans, proof templates, ask scripts, drills, interview preparation and resume help. Ask for an interview and I'll set one up in AI Interview.">
          <Button variant="ghost" onClick={newChat}>New chat</Button>
        </PageHead>
        <ProfileStatus />
        <div className="space-y-4">
          {messages.length === 0 && (
            <div className="flex flex-wrap gap-2">
              {starters.map((s) => (
                <button key={s} onClick={() => submit(s)} className="rounded-full border border-slate-300 bg-white px-3 py-1.5 text-sm hover:bg-slate-50">
                  {s}
                </button>
              ))}
            </div>
          )}
          {messages.map((m) => (
            <div key={m.id} className={m.role === "user" ? "ml-auto max-w-xl rounded-xl bg-indigo-600 px-4 py-2 text-sm text-white" : "max-w-3xl"}>
              {m.role === "user" ? m.content : <Markdown text={m.content} />}
              {m.cards.length > 0 && (
                <MessageCards
                  cards={m.cards}
                  pendingLaunch={convo.data?.awaiting_confirmation ?? null}
                  deciding={decide.isPending}
                  onDecide={(launchId, accept, consents) =>
                    decide.mutateAsync({ launchId, accept, consents }).catch((e) => setError(friendly(e)))
                  }
                  conversationId={id ?? undefined}
                  onSay={submit}
                  onReply={() => convo.refetch()}
                />
              )}
            </div>
          ))}
          {(send.isPending || decide.isPending) && <Badge tone="indigo">thinking…</Badge>}
          <div ref={end} />
        </div>
        <form
          className="sticky bottom-0 mt-6 flex gap-2 bg-slate-50 py-3"
          onSubmit={(e) => {
            e.preventDefault();
            submit(text);
          }}
        >
          <TextArea aria-label="Message the coach" rows={2} value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask the coach…" />
          <Button type="submit" disabled={send.isPending || !text.trim()}>Send</Button>
        </form>
        <ErrorNote error={error} />
      </section>
      <aside className="hidden w-56 shrink-0 lg:block">
        <p className="mb-2 text-xs font-semibold uppercase text-slate-400">Conversations</p>
        {conversations.data?.map((c) => (
          <button key={c.id} onClick={() => setId(c.id)} className={`block w-full truncate rounded px-2 py-1 text-left text-sm ${c.id === id ? "bg-indigo-50 text-indigo-700" : "hover:bg-slate-100"}`}>
            {c.title || "New chat"}
          </button>
        ))}
      </aside>
    </div>
  );
}
