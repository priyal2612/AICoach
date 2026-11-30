import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MessageCards } from "./MessageCards";

const launch = {
  type: "interview_confirmation",
  data: {
    launch_id: "L1",
    status: "proposed",
    config: { role: "Backend Developer", assessment_mode: "conversational", interaction_channel: "text", purpose: "practice", question_limit: 3 },
    credits: 1,
    required_consents: [{ kind: "ai_processing", text: "My answers are evaluated by AI." }],
    session_id: null,
    url: null,
  },
};

describe("the Coach's interview confirmation card", () => {
  it("needs every consent before it confirms", () => {
    const onDecide = vi.fn();
    render(<MessageCards cards={[launch]} pendingLaunch="L1" deciding={false} onDecide={onDecide} />);
    const confirm = screen.getByRole("button", { name: "Confirm and create" });
    expect(confirm).toHaveProperty("disabled", true);
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(confirm);
    expect(onDecide).toHaveBeenCalledWith("L1", true, ["ai_processing"]);
  });

  it("is closed when it is not the open proposal", () => {
    render(<MessageCards cards={[launch]} pendingLaunch={null} deciding={false} onDecide={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Confirm and create" })).toBeNull();
    expect(screen.getByText(/This proposal is closed/)).toBeTruthy();
  });
});
