"use client";
// Camera-side proctoring signals for video interviews the candidate agreed to have proctored. All of it runs in the
// browser; no image or video leaves it for this (the recording, if consented, is separate):
//
// * camera_off      - periods with no working camera (none at the start, track ended or muted), with their length;
// * mic_muted       - periods with the microphone track muted or ended;
// * no_face_visible - periods of 1 s or more with no face in frame;
// * multiple_faces  - stretches of 1 s or more with more than one face in frame;
// * looking_away    - stretches of 1 s or more with the head turned or tilted well away from where the candidate
//                     normally faces (their own baseline, so an off-centre camera is fine), or the eyes off-screen;
// * phone_visible   - a phone in frame for 1 s or more;
// * book_visible    - a book in frame for 1 s or more;
// * another_person  - a second person (a body, not only a face) in frame for 1 s or more.
//
// 1 s is shorter than the time between checks (~1.3 s), so one sighting is enough: a period opens when something is
// seen and closes at the next check without it, which is already 1 s or more. Mistakes on a single frame count too.
//
// Detection is MediaPipe in this browser (vision.ts). Where it can't load, the browser's built-in FaceDetector
// counts faces (no head pose, gaze or objects); with neither, the page says the check is unavailable.
// Faces are counted and their direction measured, never recognised or judged (proctoring/policies.py).
//
// While a period is open the candidate sees a short warning (`alerts`), so they can fix it straight away.
import { useEffect, useRef, useState, type RefObject } from "react";
import type { Proctoring } from "./use-proctoring";
import { loadVision, type FaceFrame, type ObjectFrame } from "./vision";

const CHECK_EVERY_MS = 1000;
const MAX_FAILURES = 5; // frames in a row that fail before retrying on the CPU / giving up
// How long something must last to count (and to warn the candidate): 1 s for every check.
export const MIN_MS = {
  no_face_visible: 1000,
  multiple_faces: 1000,
  looking_away: 1000,
  phone_visible: 1000,
  book_visible: 1000,
  another_person: 1000,
} as const;
export type Watched = keyof typeof MIN_MS;

/** What the candidate is told while a period is open. */
export const ALERTS: Record<Watched, string> = {
  no_face_visible: "We can't see your face - please stay in front of the camera.",
  multiple_faces: "More than one face is in view.",
  looking_away: "Please look at the screen.",
  phone_visible: "A phone is in view - please put it away.",
  book_visible: "A book or notes are in view.",
  another_person: "Someone else seems to be in the room.",
};

// head turned or tilted this far from the candidate's own baseline counts as looking away
const MAX_YAW = 30;
const MAX_PITCH = 22;
const BASELINE_FRAMES = 8;

/** basic = only face counting (the browser's FaceDetector); on = MediaPipe (faces, direction, objects). */
export type FaceCheck = "off" | "starting" | "on" | "basic" | "unavailable";
export type CameraProctoring = { status: FaceCheck; alerts: string[] };

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type FaceDetectorCtor = new (options: { fastMode?: boolean; maxDetectedFaces?: number }) => { detect: (image: any) => Promise<unknown[]> };

async function nativeFaceCounter(): Promise<((video: HTMLVideoElement) => Promise<number>) | null> {
  const Ctor = (globalThis as unknown as { FaceDetector?: FaceDetectorCtor }).FaceDetector;
  if (!Ctor) return null;
  try {
    const detector = new Ctor({ fastMode: true, maxDetectedFaces: 3 });
    return async (video) => (await detector.detect(video)).length;
  } catch {
    return null; // present but not supported on this device
  }
}

/** A start/stop timer for one kind of period: `open()` when it starts, `close()` reports it if long enough. */
export function period(report: Proctoring["report"], kind: string, minMs = 0) {
  let since = 0;
  return {
    open: () => { if (!since) since = Date.now(); },
    close: () => {
      if (!since) return;
      const ms = Date.now() - since;
      since = 0;
      if (ms >= minMs) report(kind, ms);
    },
    /** open long enough to count (and to warn about) */
    get due() { return since > 0 && Date.now() - since >= minMs; },
  };
}

const median = (xs: number[]) => [...xs].sort((a, b) => a - b)[Math.floor(xs.length / 2)];

/** Decides "looking away" against the candidate's own usual head position, learnt from the first few frames. */
export function gazeJudge() {
  const yaws: number[] = [];
  const pitches: number[] = [];
  return (f: FaceFrame): boolean => {
    if (f.faces !== 1 || f.yaw === null || f.pitch === null) return false;
    if (yaws.length < BASELINE_FRAMES) {
      if (!f.eyesAway && Math.abs(f.yaw) < MAX_YAW && Math.abs(f.pitch) < MAX_PITCH) {
        yaws.push(f.yaw);
        pitches.push(f.pitch);
      }
      return f.eyesAway || Math.abs(f.yaw) > MAX_YAW + 5 || Math.abs(f.pitch) > MAX_PITCH + 5;
    }
    return f.eyesAway || Math.abs(f.yaw - median(yaws)) > MAX_YAW || Math.abs(f.pitch - median(pitches)) > MAX_PITCH;
  };
}

type Options = {
  proctoring: Proctoring;
  enabled: boolean;
  stream: MediaStream | null;
  hasCamera: boolean;
  video: RefObject<HTMLVideoElement | null>;
};

export function useCameraProctoring({ proctoring, enabled, stream, hasCamera, video }: Options): CameraProctoring {
  const [status, setStatus] = useState<FaceCheck>("off");
  const [alerts, setAlerts] = useState<string[]>([]);
  const cameraOn = useRef(false);

  // camera and microphone: track state -> timed periods
  useEffect(() => {
    if (!enabled || !stream) return;
    const { report, flush } = proctoring;
    const cameraOff = period(report, "camera_off");
    const micMuted = period(report, "mic_muted");
    const cam = hasCamera ? stream.getVideoTracks()[0] : undefined;
    const mic = stream.getAudioTracks()[0];
    const camState = () => {
      cameraOn.current = !!cam && cam.readyState === "live" && !cam.muted && cam.enabled;
      if (cameraOn.current) cameraOff.close(); else cameraOff.open();
    };
    const micState = () => {
      const on = !!mic && mic.readyState === "live" && !mic.muted && mic.enabled;
      if (on) micMuted.close(); else micMuted.open();
    };
    camState();
    micState();
    const tracks: [MediaStreamTrack | undefined, () => void][] = [[cam, camState], [mic, micState]];
    const listen = (on: boolean) => {
      for (const [track, fn] of tracks) {
        for (const ev of ["mute", "unmute", "ended"]) {
          if (on) track?.addEventListener(ev, fn); else track?.removeEventListener(ev, fn);
        }
      }
    };
    listen(true);
    return () => {
      listen(false);
      cameraOff.close();
      micMuted.close();
      flush(true);
    };
  }, [enabled, stream, hasCamera, proctoring]);

  // what is in frame: checked every second while the camera works
  useEffect(() => {
    if (!enabled || !stream || !hasCamera) {
      setStatus("off");
      setAlerts([]);
      return;
    }
    const { report, flush } = proctoring;
    const open = Object.fromEntries(
      (Object.keys(MIN_MS) as Watched[]).map((k) => [k, period(report, k, MIN_MS[k])]),
    ) as Record<Watched, ReturnType<typeof period>>;
    const set = (k: Watched, on: boolean) => (on ? open[k].open() : open[k].close());
    const closeAll = () => (Object.keys(open) as Watched[]).forEach((k) => open[k].close());
    const lookingAway = gazeJudge();
    let stopped = false;
    let timer = 0;
    let shown = "";
    let close: () => void = () => {};
    setStatus("starting");

    const showAlerts = () => {
      const now = (Object.keys(open) as Watched[]).filter((k) => open[k].due).map((k) => ALERTS[k]);
      const key = now.join("|");
      if (key !== shown) {
        shown = key;
        setAlerts(now);
      }
    };

    (async () => {
      let vision = await loadVision();
      const native = vision ? null : await nativeFaceCounter();
      if (stopped) {
        vision?.close();
        return;
      }
      if (!vision && !native) {
        setStatus("unavailable");
        return;
      }
      setStatus(vision ? "on" : "basic");
      if (vision) close = vision.close;
      let lastAt = 0;
      let failures = 0; // frames in a row that couldn't be checked
      // Every frame failing used to be swallowed, so the badge said "on" while nothing was checked. A GPU model can
      // load and still fail on each frame (some Windows GPUs): retry once on the CPU, else say the checks are off.
      const recover = async (): Promise<boolean> => {
        if (vision?.delegate === "GPU") {
          vision.close();
          close = () => {};
          vision = await loadVision("CPU");
          if (stopped) {
            vision?.close();
            return false;
          }
          if (vision) {
            close = vision.close;
            lastAt = 0;
            return true;
          }
        }
        closeAll();
        setStatus("unavailable");
        return false;
      };
      const tick = async () => {
        if (stopped) return;
        const v = video.current;
        if (v && v.readyState >= 2 && cameraOn.current) {
          try {
            const at = Math.max(performance.now(), lastAt + 1); // MediaPipe wants increasing timestamps
            lastAt = at;
            let faces: FaceFrame | null = null;
            if (vision) faces = vision.faces(v, at);
            else if (native) faces = { faces: await native(v), yaw: null, pitch: null, eyesAway: false };
            if (faces) {
              set("no_face_visible", faces.faces === 0);
              set("multiple_faces", faces.faces >= 2);
              set("looking_away", lookingAway(faces));
            }
            if (vision?.objects) { // every check: it runs in a worker, so it costs the page nothing
              const o: ObjectFrame = await vision.objects(v, at); // in a worker: the page keeps running meanwhile
              if (stopped) return;
              set("phone_visible", o.phones > 0);
              set("book_visible", o.books > 0);
              set("another_person", o.people >= 2);
            }
            failures = 0;
          } catch (e) {
            // a frame that couldn't be read: skip it, unless it keeps happening
            failures += 1;
            if (failures === 1) console.warn("[proctoring] camera check failed on a frame", e);
            if (failures >= MAX_FAILURES) {
              failures = 0;
              if (!(await recover())) return;
            }
          }
        } else {
          closeAll(); // camera off is reported as camera_off, not as "no face"
        }
        showAlerts();
        if (!stopped) timer = window.setTimeout(tick, CHECK_EVERY_MS);
      };
      void tick();
    })();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      closeAll();
      close();
      setAlerts([]);
      flush(true);
    };
  }, [enabled, stream, hasCamera, proctoring, video]);

  return { status, alerts };
}
