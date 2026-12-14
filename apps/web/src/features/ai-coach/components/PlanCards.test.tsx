import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { coachApi } from "../api/coach-api";
import type { Roadmap } from "../types";
import { MessageCards } from "./MessageCards";

vi.mock("../api/coach-api", () => ({
  coachApi: {
    answerIntake: vi.fn(),
    lighten: vi.fn(),
    applyLighten: vi.fn(),
    startWeek: vi.fn(),
    blockTask: vi.fn(),
    answerDrill: vi.fn(),
  },
}));

const noop = { pendingLaunch: null, deciding: false, onDecide: vi.fn() };

const intake = {
  type: "intake",
  data: {
    goal: "Design Lead",
    goal_type: "role",
    question: "How much time?",
    options: {
      hours_band: [{ value: "2-3", label: "2–3 hrs" }, { value: "4-6", label: "4–6 hrs" }, { value: "7+", label: "7+ hrs" }],
      readiness: [{ value: "3m", label: "3 months" }, { value: "6m", label: "6 months" }, { value: "none", label: "No rush" }],
    },
  },
};

const task = {
  id: "t1", step_id: "s1", order: 1, week: 1, title: "Run a design crit", kind: "practice" as const, minutes: 120, skills: ["Design critique"],
  leverage: "medium" as const, needs_others: true, artifact: "", status: "todo" as const, note: "", replaces: null,
};
const roadmap: Roadmap = {
  id: "r1", goal: "Design Lead", current_level: "intermediate", hours_per_week: 3, hours_band: "2-3", target_date: null, total_hours: 40,
  weeks: 17, feasible: true, note: "", progress: { done: 0, total: 1, tasks_done: 0, tasks_total: 1 },
  actions: [{ id: "start_week", label: "Start week 1" }, { id: "lighten", label: "Make it lighter" }, { id: "calendar", label: "Add it to my calendar" }],
  steps: [{ id: "s1", order: 1, title: "Build Mentoring", objective: "", est_hours: 10, weeks: [1, 3], label: "Wk 1–3", subtopics: [],
            milestone: "", resources: [], status: "todo", tasks: [task] }],
};

beforeEach(() => vi.clearAllMocks());

describe("intake chips", () => {
  it("send both answers once both are picked", async () => {
    const reply = { conversation_id: "c1", message_id: "m1", text: "plan", cards: [], mode: "single", capabilities: ["roadmap"], awaiting_confirmation: null };
    vi.mocked(coachApi.answerIntake).mockResolvedValue(reply);
    const onReply = vi.fn();
    render(<MessageCards cards={[intake]} {...noop} conversationId="c1" onReply={onReply} />);
    fireEvent.click(screen.getByRole("button", { name: "2–3 hrs" }));
    expect(coachApi.answerIntake).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "6 months" }));
    await waitFor(() => expect(onReply).toHaveBeenCalledWith(reply));
    expect(coachApi.answerIntake).toHaveBeenCalledWith("c1", { goal: "Design Lead", goal_type: "role", hours_band: "2-3", readiness: "6m" });
  });
});

describe("the plan card", () => {
  it("shows week ranges and the one-tap actions", () => {
    render(<MessageCards cards={[{ type: "roadmap", data: roadmap }]} {...noop} />);
    expect(screen.getByText("Wk 1–3")).toBeTruthy();
    for (const name of ["Start week 1", "Make it lighter", "Add it to my calendar"]) expect(screen.getByRole("button", { name })).toBeTruthy();
  });

  it("previews lighter options and applies the chosen one", async () => {
    vi.mocked(coachApi.lighten).mockResolvedValue({
      roadmap_id: "r1", current_week: 4, missed: 2, end_week: 17, target_week: 26, recommended: "redistribute",
      options: [{ id: "redistribute", title: "Spread missed work", summary: "Move 2 missed tasks.", new_end_week: 18, minutes_saved: 0,
                  hours_band: null, fits_target: true, changes: [{ task_id: "t1", title: "Run a design crit", action: "move", to_week: 5, reason: "missed" }] }],
    });
    vi.mocked(coachApi.applyLighten).mockResolvedValue({ applied: "redistribute", summary: "Moved 2 tasks.", new_end_week: 18 });
    render(<MessageCards cards={[{ type: "roadmap", data: roadmap }]} {...noop} />);
    fireEvent.click(screen.getByRole("button", { name: "Make it lighter" }));
    fireEvent.click(await screen.findByRole("button", { name: "Use this" }));
    await waitFor(() => expect(coachApi.applyLighten).toHaveBeenCalledWith("r1", "redistribute"));
    expect(await screen.findByText(/ends in week 18/)).toBeTruthy();
  });

  it("offers a solo stand-in when a task needing others is blocked", async () => {
    vi.mocked(coachApi.blockTask).mockResolvedValue({
      blocked: { ...task, status: "blocked" },
      added: { ...task, id: "t2", title: "Self-crit one flow", minutes: 25, needs_others: false },
      options: [],
    });
    render(<MessageCards cards={[{ type: "roadmap", data: roadmap }]} {...noop} />);
    fireEvent.click(screen.getByText("1 tasks"));
    fireEvent.click(screen.getByRole("button", { name: "Can't do this one" }));
    expect(await screen.findByText("Self-crit one flow")).toBeTruthy();
  });
});

describe("a drill", () => {
  it("sends the reply and shows the scored feedback", async () => {
    const drill = {
      id: "d1", kind: "stakeholder_pushback", title: "Stakeholder pushback", brief: "", role: "Design Lead",
      scenario: { setting: "A review.", counterpart: "EM", goal: "A decision", opening: "Why now?" },
      turns: [], status: "active" as const, overall: null, dimensions: ["listening"], max_turns: 3, prompt: "Why now?",
    };
    vi.mocked(coachApi.answerDrill).mockResolvedValue({
      ...drill, prompt: "And the data?",
      turns: [{ prompt: "Why now?", answer: "Because…", feedback: { scores: [{ dimension: "listening", score: 4, quote: "" }], score: 80,
               went_well: ["named the goal"], improve: ["a trade-off"], stronger_response: "Ship the core first.", next_prompt: "And the data?", adjustments: [] } }],
    });
    render(<MessageCards cards={[{ type: "drill", data: drill }]} {...noop} />);
    fireEvent.change(screen.getByLabelText("Your reply"), { target: { value: "Because…" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reply" }));
    expect(await screen.findByText("listening 4/5")).toBeTruthy();
    expect(screen.getByText(/Ship the core first/)).toBeTruthy();
  });
});
