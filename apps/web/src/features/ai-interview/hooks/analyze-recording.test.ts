import { describe, expect, it } from "vitest";
import { clock, Segments } from "./analyze-recording";

describe("checking a recording", () => {
  it("turns per-second samples into timestamped findings; anything seen for 1 s counts", () => {
    const s = new Segments();
    // a phone from 10 s to 14 s; a 1-second glimpse of a book at 20 s; no face from 30 s to the end (35 s)
    for (let t = 0; t <= 34; t++) {
      s.update(t, { phone_visible: t >= 10 && t < 14, book_visible: t === 20, no_face_visible: t >= 30 });
    }
    expect(s.finish(35)).toEqual([
      { kind: "phone_visible", label: "Phone in view", start_s: 10, end_s: 14 },
      { kind: "book_visible", label: "Book or notes in view", start_s: 20, end_s: 21 },
      { kind: "no_face_visible", label: "No face visible", start_s: 30, end_s: 35 },
    ]);
  });

  it("keeps signals that weren't sampled this step open (objects are checked every 2nd second)", () => {
    const s = new Segments();
    s.update(0, { phone_visible: true });
    s.update(1, { no_face_visible: false }); // no object sample: the phone stays open
    s.update(2, { phone_visible: true });
    s.update(4, { phone_visible: false });
    expect(s.finish(5).map((f) => [f.kind, f.start_s, f.end_s])).toEqual([["phone_visible", 0, 4]]);
  });

  it("writes times as m:ss, or h:mm:ss past an hour", () => {
    expect(clock(75.6)).toBe("1:15");
    expect(clock(3725)).toBe("1:02:05");
  });
});
