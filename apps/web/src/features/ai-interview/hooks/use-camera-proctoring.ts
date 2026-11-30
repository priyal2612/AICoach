"use client";
// Camera-side proctoring signals for video interviews the candidate agreed to have proctored. All of it runs in the
// browser; no image or video leaves it for this (the recording, if consented, is separate):
//
// * camera_off      - periods with no working camera (none at the start, track ended or muted), with their length;
// * mic_muted       - periods with the microphone track muted or ended;
// * no_face_visible - periods of 3 s or more with no face in frame;
// * multiple_faces  - stretches of 2 s or more with more than one face in frame.
//
// Faces are counted, never recognised or judged (proctoring/policies.py). The counter is the browser's built-in
// FaceDetector where it exists; FACE_DETECTORS is the place to add another (for example MediaPipe) - until then,
// a browser without one reports "unavailable" and no face signals are sent.
import { useEffect, useRef, useState, type RefObject } from "react";
import type { Proctoring } from "./use-proctoring";

const CHECK_EVERY_MS = 2000;
const NO_FACE_MIN_MS = 3000;
const MANY_FACES_MIN_MS = 2000;

export type FaceCheck = "off" | "starting" | "on" | "unavailable";
type CountFaces = (video: HTMLVideoElement) => Promise<number>;

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type FaceDetectorCtor = new (options: { fastMode?: boolean; maxDetectedFaces?: number }) => { detect: (image: any) => Promise<unknown[]> };

async function nativeDetector(): Promise<CountFaces | null> {
  const Ctor = (globalThis as unknown as { FaceDetector?: FaceDetectorCtor }).FaceDetector;
  if (!Ctor) return null;
  try {
    const detector = new Ctor({ fastMode: true, maxDetectedFaces: 3 });
    return async (video) => (await detector.detect(video)).length;
  } catch {
    return null; // present but not supported on this device
  }
}

/** Tried in order; the first that is available counts faces. */
export const FACE_DETECTORS: (() => Promise<CountFaces | null>)[] = [nativeDetector];

/** A start/stop timer for one kind of period: `open()` when it starts, `close()` reports it if long enough. */
function period(report: Proctoring["report"], kind: string, minMs = 0) {
  let since = 0;
  return {
    open: () => { if (!since) since = Date.now(); },
    close: () => {
      if (!since) return;
      const ms = Date.now() - since;
      since = 0;
      if (ms >= minMs) report(kind, ms);
    },
    get active() { return since > 0; },
  };
}

type Options = {
  proctoring: Proctoring;
  enabled: boolean;
  stream: MediaStream | null;
  hasCamera: boolean;
  video: RefObject<HTMLVideoElement | null>;
};

export function useCameraProctoring({ proctoring, enabled, stream, hasCamera, video }: Options): FaceCheck {
  const [faceCheck, setFaceCheck] = useState<FaceCheck>("off");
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

  // faces: count every few seconds while the camera works
  useEffect(() => {
    if (!enabled || !stream || !hasCamera) {
      setFaceCheck("off");
      return;
    }
    const { report, flush } = proctoring;
    const noFace = period(report, "no_face_visible", NO_FACE_MIN_MS);
    const manyFaces = period(report, "multiple_faces", MANY_FACES_MIN_MS);
    let stopped = false;
    let timer = 0;
    setFaceCheck("starting");
    (async () => {
      let count: CountFaces | null = null;
      for (const make of FACE_DETECTORS) if (!count) count = await make();
      if (stopped) return;
      if (!count) {
        setFaceCheck("unavailable");
        return;
      }
      setFaceCheck("on");
      const tick = async () => {
        const v = video.current;
        if (stopped) return;
        if (v && v.readyState >= 2 && cameraOn.current) {
          try {
            const n = await count!(v);
            if (n === 0) noFace.open(); else noFace.close();
            if (n >= 2) manyFaces.open(); else manyFaces.close();
          } catch {
            /* a frame that couldn't be read: skip it */
          }
        } else {
          noFace.close(); // camera off is reported as camera_off, not as "no face"
          manyFaces.close();
        }
        if (!stopped) timer = window.setTimeout(tick, CHECK_EVERY_MS);
      };
      void tick();
    })();
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      noFace.close();
      manyFaces.close();
      flush(true);
    };
  }, [enabled, stream, hasCamera, proctoring, video]);

  return faceCheck;
}
