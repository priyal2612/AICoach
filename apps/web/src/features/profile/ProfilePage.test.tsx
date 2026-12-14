import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { type Profile, profileApi } from "./api";
import { ProfilePage } from "./ProfilePage";
import { ProfileStatus } from "./ProfileStatus";

vi.mock("./api", async (orig) => ({
  ...(await orig<typeof import("./api")>()),
  profileApi: { get: vi.fn(), save: vi.fn(), uploadResume: vi.fn(), removeResume: vi.fn() },
}));

const blank: Profile = {
  career_stage: "", headline: "", current_role: "", current_company: "", target_role: "", years_experience: 0, education: "",
  graduation_year: null, location: "", skills: [], experience: [], projects: [], has_resume: false, resume_name: "", resume_words: 0,
  plan: "free", complete: false,
};

function wrap(ui: ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

beforeEach(() => vi.clearAllMocks());

describe("the profile page", () => {
  it("asks fresher questions for a fresher and saves them", async () => {
    vi.mocked(profileApi.get).mockResolvedValue(blank);
    vi.mocked(profileApi.save).mockImplementation(async (b) => ({ ...blank, ...b, complete: true }) as Profile);
    wrap(<ProfilePage />);
    fireEvent.click(await screen.findByRole("button", { name: /I'm a fresher/ }));
    expect(screen.getByLabelText("Graduation year")).toBeTruthy();
    expect(screen.queryByLabelText("Current company")).toBeNull();
    fireEvent.change(screen.getByLabelText(/^Degree and college/), { target: { value: "B.Tech CSE, VIT" } });
    fireEvent.change(screen.getByLabelText(/^Skills/), { target: { value: "Python, SQL" } });
    fireEvent.click(screen.getByRole("button", { name: "Save profile" }));
    await waitFor(() => expect(profileApi.save).toHaveBeenCalled());
    const body = vi.mocked(profileApi.save).mock.calls[0][0];
    expect(body.career_stage).toBe("fresher");
    expect(body.education).toBe("B.Tech CSE, VIT");
    expect(body.skills?.map((s) => s.name)).toEqual(["Python", "SQL"]);
    expect(await screen.findByRole("link", { name: /Chat with the AI Coach →/ })).toBeTruthy();
  });

  it("asks about work for someone working", async () => {
    vi.mocked(profileApi.get).mockResolvedValue({ ...blank, career_stage: "experienced" });
    wrap(<ProfilePage />);
    expect(await screen.findByLabelText("Current company")).toBeTruthy();
    expect(screen.getByText("Work experience")).toBeTruthy();
  });

  it("fills the form from an uploaded resume", async () => {
    vi.mocked(profileApi.get).mockResolvedValue({ ...blank, career_stage: "fresher" });
    vi.mocked(profileApi.uploadResume).mockResolvedValue({
      words: 180, skills_found: ["python", "django"], preview: "", filled: ["projects"],
      profile: { ...blank, career_stage: "fresher", has_resume: true, resume_name: "cv.pdf", resume_words: 180,
                 projects: [{ title: "Canteen app", org: "", start: "", end: "", current: false, summary: "Django API" }] },
    });
    wrap(<ProfilePage />);
    const file = new File(["%PDF"], "cv.pdf", { type: "application/pdf" });
    fireEvent.change(await screen.findByLabelText("Resume file"), { target: { files: [file] } });
    expect(await screen.findByDisplayValue("Canteen app")).toBeTruthy();
    expect(screen.getByText(/Filled in: projects/)).toBeTruthy();
    expect(screen.getByText(/cv.pdf · 180 words/)).toBeTruthy();
  });
});

describe("the Coach's profile bar", () => {
  it("nudges to set up a profile when there's little to go on", async () => {
    vi.mocked(profileApi.get).mockResolvedValue(blank);
    wrap(<ProfileStatus />);
    expect((await screen.findByRole("link", { name: "Set up my profile" })).getAttribute("href")).toBe("/profile");
  });

  it("shows what it is using", async () => {
    vi.mocked(profileApi.get).mockResolvedValue({ ...blank, career_stage: "fresher", education: "B.Tech CSE", graduation_year: 2026,
                                                  target_role: "Backend Developer", has_resume: true, complete: true });
    wrap(<ProfileStatus />);
    expect(await screen.findByText("Fresher · B.Tech CSE · class of 2026 · aiming for Backend Developer")).toBeTruthy();
  });
});
