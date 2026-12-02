"use client";
// Checks a finished interview recording for the same things the live camera checks look for, and says WHEN:
// no face, more than one face, looking away, a phone, a book or notes, another person. Runs in this browser with
// the same MediaPipe models (vision.ts): the video is stepped through one frame per second (objects every second
// frame), so a 20-minute interview takes a minute or two. Like the live checks, findings are things for a person to
// look at in the recording, never a verdict.
import { gazeJudge, MIN_MS, type Watched } from "./use-camera-proctoring";
import { loadVision } from "./vision";

const STEP_S = 1;
const OBJECTS_EVERY = 2;
const SEEK_TIMEOUT_MS = 5000;

export const FINDING_LABELS: Record<Watched, string> = {
  no_face_visible: "No face visible",
  multiple_faces: "More than one face",
  looking_away: "Looking away from the screen",
  phone_visible: "Phone in view",
  book_visible: "Book or notes in view",
  another_person: "Another person in view",
};

export type Finding = { kind: Watched; label: string; start_s: number; end_s: number };
export type RecordingCheck = { duration_s: number; checked_s: number; findings: Finding[] };

/** Turns per-second yes/no samples into periods, keeping those that lasted as long as the live checks require. */
export class Segments {
  private open = new Map<Watched, number>();
  readonly findings: Finding[] = [];

  update(t: number, seen: Partial<Record<Watched, boolean>>) {
    for (const [kind, on] of Object.entries(seen) as [Watched, boolean][]) {
      const since = this.open.get(kind);
      if (on && since === undefined) this.open.set(kind, t);
      else if (!on && since !== undefined) this.close(kind, since, t);
    }
  }

  finish(t: number): Finding[] {
    for (const [kind, since] of [...this.open]) this.close(kind, since, t);
    return this.findings.sort((a, b) => a.start_s - b.start_s);
  }

  private close(kind: Watched, since: number, t: number) {
    this.open.delete(kind);
    if ((t - since) * 1000 >= MIN_MS[kind]) {
      this.findings.push({ kind, label: FINDING_LABELS[kind], start_s: since, end_s: t });
    }
  }
}

function once(el: HTMLMediaElement, event: string, timeoutMs = SEEK_TIMEOUT_MS): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { el.removeEventListener(event, done); reject(new Error(`${event} timed out`)); }, timeoutMs);
    function done() { clearTimeout(timer); el.removeEventListener(event, done); resolve(); }
    el.addEventListener(event, done);
  });
}

/** Browser-made WebM files often say their length is Infinity until the end is read; seek far to learn it. */
async function knownDuration(video: HTMLVideoElement): Promise<number> {
  if (Number.isFinite(video.duration) && video.duration > 0) return video.duration;
  const changed = once(video, "durationchange", 15_000);
  video.currentTime = 1e101;
  await changed.catch(() => undefined);
  const d = video.duration;
  video.currentTime = 0;
  await once(video, "seeked").catch(() => undefined);
  return Number.isFinite(d) ? d : 0;
}

export async function analyzeRecording(
  url: string,
  onProgress: (checked_s: number, duration_s: number) => void,
  signal?: AbortSignal,
): Promise<RecordingCheck> {
  // The whole file, held in this browser: seeking a local copy is fast and works whatever the server supports.
  const res = await fetch(url, { signal });
  if (!res.ok) throw new Error(`The recording couldn't be loaded (${res.status}).`);
  const local = URL.createObjectURL(await res.blob());
  const vision = await loadVision();
  if (!vision) {
    URL.revokeObjectURL(local);
    throw new Error("The camera-check models couldn't load in this browser.");
  }
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  video.src = local;
  try {
    await once(video, "loadeddata", 30_000);
    const duration = await knownDuration(video);
    if (!duration) throw new Error("The recording's length couldn't be read.");
    const segments = new Segments();
    const away = gazeJudge();
    let t = 0;
    let n = 0;
    for (; t < duration; t += STEP_S, n++) {
      signal?.throwIfAborted(); // a cancelled check is not a (partial) result
      video.currentTime = t;
      try {
        await once(video, "seeked");
      } catch {
        continue; // a frame that couldn't be reached: skip it
      }
      const at = n * 1000 + 1; // increasing timestamps, as MediaPipe's video mode wants
      const f = vision.faces(video, at);
      const seen: Partial<Record<Watched, boolean>> = {
        no_face_visible: f.faces === 0,
        multiple_faces: f.faces >= 2,
        looking_away: away(f),
      };
      if (vision.objects && n % OBJECTS_EVERY === 0) {
        const o = await vision.objects(video, at);
        seen.phone_visible = o.phones > 0;
        seen.book_visible = o.books > 0;
        seen.another_person = o.people >= 2;
      }
      segments.update(t, seen);
      onProgress(t, duration);
    }
    const end = Math.min(t, duration);
    onProgress(end, duration);
    return { duration_s: duration, checked_s: end, findings: segments.finish(end) };
  } finally {
    vision.close();
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(local);
  }
}

export function clock(s: number): string {
  const whole = Math.max(0, Math.floor(s));
  const h = Math.floor(whole / 3600);
  const m = Math.floor((whole % 3600) / 60);
  const sec = String(whole % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}
