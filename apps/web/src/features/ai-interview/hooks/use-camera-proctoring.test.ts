import { afterEach, describe, expect, it, vi } from "vitest";
import { gazeJudge, period } from "./use-camera-proctoring";
import { eyesAway, headAngles } from "./vision";

const face = (yaw: number, pitch: number, away = false) => ({ faces: 1, yaw, pitch, eyesAway: away });

/** A column-major 4x4 rotation about the vertical axis (a head turn). */
function turned(deg: number): number[] {
  const a = (deg * Math.PI) / 180;
  const [c, s] = [Math.cos(a), Math.sin(a)];
  // columns: [c,0,-s,0] [0,1,0,0] [s,0,c,0] [0,0,0,1]
  return [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1];
}

describe("camera checks", () => {
  afterEach(() => vi.useRealTimers());

  it("reads a head turn from the face's transformation matrix", () => {
    expect(headAngles(turned(40)).yaw).toBeCloseTo(40, 3);
    expect(headAngles(turned(0)).pitch).toBeCloseTo(0, 3);
  });

  it("judges looking away against the candidate's own usual position", () => {
    const away = gazeJudge();
    for (let i = 0; i < 8; i++) away(face(20, 5)); // an off-centre camera: they normally face 20 degrees
    expect(away(face(22, 6))).toBe(false);
    expect(away(face(-15, 5))).toBe(true); // 35 degrees from their usual position
    expect(away(face(20, 30))).toBe(true); // head tilted well down
    expect(away(face(20, 5, true))).toBe(true); // eyes off-screen
    expect(away({ faces: 0, yaw: null, pitch: null, eyesAway: false })).toBe(false); // no face is its own signal
  });

  it("reads eyes off-screen from the blendshapes, but not a blink", () => {
    expect(eyesAway({ eyeLookOutLeft: 0.8, eyeLookInRight: 0.7 })).toBe(true);
    expect(eyesAway({ eyeLookDownLeft: 0.7, eyeLookDownRight: 0.7 })).toBe(true);
    expect(eyesAway({ eyeLookDownLeft: 0.7, eyeLookDownRight: 0.7, eyeBlinkLeft: 0.9, eyeBlinkRight: 0.9 })).toBe(false);
    expect(eyesAway({ eyeLookOutLeft: 0.2 })).toBe(false);
  });

  it("reports a period only once it lasted long enough", () => {
    vi.useFakeTimers();
    const report = vi.fn();
    const p = period(report, "phone_visible", 2000);
    p.open();
    vi.advanceTimersByTime(1000);
    expect(p.due).toBe(false);
    p.close();
    expect(report).not.toHaveBeenCalled(); // a glimpse is not a signal
    p.open();
    vi.advanceTimersByTime(2500);
    expect(p.due).toBe(true);
    p.close();
    expect(report).toHaveBeenCalledWith("phone_visible", 2500);
  });
});
