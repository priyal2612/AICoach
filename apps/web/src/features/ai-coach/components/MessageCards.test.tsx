import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { MessageCards } from "./MessageCards";

const launch = {
  type: "interview_confirmation",
  data: {
    launch_id: "L1",
    status: "proposed",
    config: { role: "Backend Developer", level: "mid-level", questions: 3, max_minutes: 30 },
    interview_id: null,
    url: null,
  },
};

describe("the Coach's interview confirmation card", () => {
  it("confirms the open proposal", () => {
    const onDecide = vi.fn();
    render(<MessageCards cards={[launch]} pendingLaunch="L1" deciding={false} onDecide={onDecide} />);
    fireEvent.click(screen.getByRole("button", { name: "Confirm and create" }));
    expect(onDecide).toHaveBeenCalledWith("L1", true, []);
  });

  it("opens the service's join link in a new tab once launched", () => {
    const launched = { type: "interview_launched", data: { ...launch.data, status: "launched", url: "https://interview.test/i/iv_1.s" } };
    render(<MessageCards cards={[launched]} pendingLaunch={null} deciding={false} onDecide={vi.fn()} />);
    const link = screen.getByRole("link", { name: "Open the interview" });
    expect(link.getAttribute("href")).toBe("https://interview.test/i/iv_1.s");
    expect(link.getAttribute("target")).toBe("_blank");
  });

  it("is closed when it is not the open proposal", () => {
    render(<MessageCards cards={[launch]} pendingLaunch={null} deciding={false} onDecide={vi.fn()} />);
    expect(screen.queryByRole("button", { name: "Confirm and create" })).toBeNull();
    expect(screen.getByText(/This proposal is closed/)).toBeTruthy();
  });
});
