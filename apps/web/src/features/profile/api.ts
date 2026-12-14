// The candidate's profile (/api/v1/host/profile): what the AI Coach reads to answer for this person.
// In knxt-platform this is the profiles app; the shapes the page needs are the same.
import { api, rawFetch } from "@/shared/api/client";

export type CareerStage = "fresher" | "experienced" | "";
export type Entry = { title: string; org: string; start: string; end: string; current: boolean; summary: string };
export type Skill = { name: string; level: "" | "beginner" | "intermediate" | "advanced"; evidence: string };

export type Profile = {
  career_stage: CareerStage;
  headline: string;
  current_role: string;
  current_company: string;
  target_role: string;
  years_experience: number;
  education: string;
  graduation_year: number | null;
  location: string;
  skills: Skill[];
  experience: Entry[];
  projects: Entry[];
  has_resume: boolean;
  resume_name: string;
  resume_words: number;
  plan: string;
  complete: boolean; // enough for the Coach to answer for them
};

export type ProfileUpdate = Partial<Omit<Profile, "has_resume" | "resume_name" | "resume_words" | "plan" | "complete">>;
export type Upload = { words: number; skills_found: string[]; preview: string; filled: string[]; profile: Profile };

export const profileApi = {
  get: () => api<Profile>("host/profile"),
  save: (body: ProfileUpdate) => api<Profile>("host/profile", { method: "PUT", body }),
  uploadResume: async (file: File): Promise<Upload> => {
    const form = new FormData();
    form.append("file", file);
    return (await rawFetch("host/profile/resume", { method: "POST", form })).json();
  },
  removeResume: () => api<Profile>("host/profile/resume", { method: "DELETE" }),
};

export const emptyEntry = (): Entry => ({ title: "", org: "", start: "", end: "", current: false, summary: "" });
