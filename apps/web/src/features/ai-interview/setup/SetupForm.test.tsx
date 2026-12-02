import { describe, expect, it } from "vitest";
import { secondsLeft } from "../mcq/McqRunner";
import { canProctor, requiredConsents } from "./SetupForm";

describe("interview setup rules shown in the UI", () => {
  it("asks only for the consents the configuration needs", () => {
    expect(requiredConsents({ recording_enabled: false, proctoring_enabled: false })).toEqual(["ai_processing"]);
    expect(requiredConsents({ recording_enabled: true, proctoring_enabled: true })).toEqual(["ai_processing", "recording", "proctoring"]);
  });

  it("offers proctoring for any video interview, and for MCQ assessments", () => {
    const conv = { assessment_mode: "conversational" as const };
    expect(canProctor({ ...conv, interaction_channel: "video", purpose: "practice" })).toBe(true);
    expect(canProctor({ ...conv, interaction_channel: "video", purpose: "assessment" })).toBe(true);
    expect(canProctor({ ...conv, interaction_channel: "voice", purpose: "assessment" })).toBe(false);
    expect(canProctor({ ...conv, interaction_channel: "text", purpose: "assessment" })).toBe(false);
    expect(canProctor({ assessment_mode: "mcq", interaction_channel: "text", purpose: "assessment" })).toBe(true);
    expect(canProctor({ assessment_mode: "mcq", interaction_channel: "text", purpose: "practice" })).toBe(false);
  });

  it("counts an MCQ deadline down to zero, never below", () => {
    const now = Date.parse("2026-11-24T10:00:00Z");
    expect(secondsLeft("2026-11-24T10:00:30Z", now)).toBe(30);
    expect(secondsLeft("2026-11-24T09:59:00Z", now)).toBe(0);
    expect(secondsLeft(null, now)).toBeNull();
  });
});
