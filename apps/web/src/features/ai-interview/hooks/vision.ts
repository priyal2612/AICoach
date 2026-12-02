"use client";
// In-browser camera analysis for proctored video interviews (MediaPipe Tasks). Frames never leave the browser:
// each check returns counts and angles only, which use-camera-proctoring turns into timed signals.
//
// * FaceLandmarker: how many faces, head turn (yaw) and tilt (pitch) from the face's transformation matrix, and where
//   the eyes point from the eye blendshapes. Used for no_face_visible, multiple_faces and looking_away.
// * ObjectDetector (EfficientDet-Lite2, COCO labels): phones, books and people in frame. Lite2 rather than the smaller
//   Lite0: on 10 photos of people holding phones it found 8 against 7, at roughly 3x the time.
//   It runs in a Web Worker (objects.worker.ts) so its ~0.3 s per frame doesn't freeze the page; where a worker
//   can't start, it runs here instead.
//
// Nothing here recognises who a face belongs to or judges an expression (proctoring/policies.py).
// The models and the WASM runtime are fetched once from MEDIAPIPE_* (Google's CDN by default; set
// NEXT_PUBLIC_MEDIAPIPE_WASM / NEXT_PUBLIC_MEDIAPIPE_MODELS to self-host them).
import type { FaceLandmarker, FaceLandmarkerResult, FilesetResolver } from "@mediapipe/tasks-vision";
import { countObjects, createObjectDetector, type ObjectFrame } from "./objects";
import type { FromWorker, ToWorker } from "./objects.worker";

export type { ObjectFrame };

const VERSION = "1.2.3"; // keep in step with package.json
const WASM = process.env.NEXT_PUBLIC_MEDIAPIPE_WASM ?? `https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@${VERSION}/wasm`;
const MODELS = process.env.NEXT_PUBLIC_MEDIAPIPE_MODELS ?? "https://storage.googleapis.com/mediapipe-models";
const FACE_MODEL = `${MODELS}/face_landmarker/face_landmarker/float16/1/face_landmarker.task`;
const OBJECT_MODEL = `${MODELS}/object_detector/efficientdet_lite2/int8/1/efficientdet_lite2.tflite`;

export type FaceFrame = {
  faces: number;
  /** Head turn left/right and tilt up/down in degrees, for the first face (null without a face). */
  yaw: number | null;
  pitch: number | null;
  /** The eyes point well away from the screen (sideways or down), from the eye blendshapes. */
  eyesAway: boolean;
};
export type Delegate = "GPU" | "CPU";
export type Vision = {
  faces: (video: HTMLVideoElement, at: number) => FaceFrame;
  /** Counts what is in the current frame; asynchronous because it normally runs in a worker. */
  objects: ((video: HTMLVideoElement, at: number) => Promise<ObjectFrame>) | null; // null: the object model didn't load
  /** Where the face model runs (the object model always runs on the CPU): a GPU model can load and still fail on
   * every frame (callers retry on CPU). */
  delegate: Delegate;
  close: () => void;
};

/** Degrees from a 4x4 transformation matrix (column-major, as MediaPipe returns it). Sign conventions don't matter:
 * callers compare against the candidate's own baseline. */
export function headAngles(m: number[]): { yaw: number; pitch: number } {
  const r = (row: number, col: number) => m[col * 4 + row];
  const deg = 180 / Math.PI;
  return {
    yaw: Math.atan2(r(0, 2), r(2, 2)) * deg,
    pitch: Math.asin(Math.max(-1, Math.min(1, -r(1, 2)))) * deg,
  };
}

type Shapes = Record<string, number>;
export function eyesAway(s: Shapes): boolean {
  const v = (k: string) => s[k] ?? 0;
  if ((v("eyeBlinkLeft") + v("eyeBlinkRight")) / 2 > 0.5) return false; // a blink pulls the "look down" scores up
  const left = (v("eyeLookOutLeft") + v("eyeLookInRight")) / 2;
  const right = (v("eyeLookInLeft") + v("eyeLookOutRight")) / 2;
  const down = (v("eyeLookDownLeft") + v("eyeLookDownRight")) / 2;
  return left > 0.6 || right > 0.6 || down > 0.6;
}

function faceFrame(res: FaceLandmarkerResult): FaceFrame {
  const faces = res.faceLandmarks.length;
  const matrix = res.facialTransformationMatrixes?.[0]?.data;
  const angles = matrix && matrix.length >= 16 ? headAngles(matrix) : null;
  const shapes: Shapes = {};
  for (const c of res.faceBlendshapes?.[0]?.categories ?? []) shapes[c.categoryName] = c.score;
  return { faces, yaw: angles?.yaw ?? null, pitch: angles?.pitch ?? null, eyesAway: faces > 0 && eyesAway(shapes) };
}

// One load at a time: MediaPipe hands each new task its WASM module through a single global (self.ModuleFactory)
// and clears it afterwards, so two loads at once (React's dev-mode double mount, the live check and the recording
// check) can fail with "ModuleFactory not set" - and the page then fell back to "not supported".
let queue: Promise<unknown> = Promise.resolve();

/** Loads the models (GPU where the browser allows it, else CPU). Null when the face model can't load. */
export function loadVision(prefer: Delegate = "GPU"): Promise<Vision | null> {
  const next = queue.then(() => load(prefer));
  queue = next.catch(() => undefined);
  return next;
}

type Counter = { count: (video: HTMLVideoElement, at: number) => Promise<ObjectFrame>; close: () => void };
const WORKER_LOAD_MS = 60_000; // a worker that never answers must not hold up the face checks (loads are queued)
const FRAME_WIDTH = 640; // frames are scaled down to this before they're sent: the model looks at 448x448 anyway

async function workerCounter(): Promise<Counter> {
  const worker = new Worker(new URL("./objects.worker.ts", import.meta.url), { type: "module" });
  const pending = new Map<number, { resolve: (f: ObjectFrame) => void; reject: (e: Error) => void }>();
  const failAll = (e: Error) => {
    for (const p of pending.values()) p.reject(e);
    pending.clear();
  };
  let loaded!: () => void;
  let failed!: (e: Error) => void;
  const ready = new Promise<void>((resolve, reject) => {
    loaded = resolve;
    failed = reject;
  });
  worker.onmessage = ({ data }: MessageEvent<FromWorker>) => {
    if (data.type === "loaded") return loaded();
    if (data.type === "failed") return failed(new Error(data.message));
    const p = pending.get(data.id);
    if (!p) return;
    pending.delete(data.id);
    if (data.type === "result") p.resolve(data.found);
    else p.reject(new Error(data.message));
  };
  worker.onerror = (e) => {
    const err = new Error(e.message || "The object-check worker stopped.");
    failed(err);
    failAll(err);
  };
  worker.postMessage({ type: "load", wasm: WASM, model: OBJECT_MODEL } satisfies ToWorker);
  const timer = setTimeout(() => failed(new Error("The object-check worker didn't start in time.")), WORKER_LOAD_MS);
  try {
    await ready;
  } catch (e) {
    worker.terminate();
    throw e;
  } finally {
    clearTimeout(timer);
  }
  let next = 0;
  return {
    count: async (video, at) => {
      const w = video.videoWidth;
      const scale = w > FRAME_WIDTH ? FRAME_WIDTH / w : 1;
      const frame = await createImageBitmap(video, scale < 1
        ? { resizeWidth: FRAME_WIDTH, resizeHeight: Math.round(video.videoHeight * scale), resizeQuality: "medium" }
        : {});
      const id = ++next;
      return new Promise<ObjectFrame>((resolve, reject) => {
        pending.set(id, { resolve, reject });
        worker.postMessage({ type: "detect", id, frame, at } satisfies ToWorker, [frame]);
      });
    },
    close: () => {
      worker.terminate();
      failAll(new Error("The object check was closed."));
    },
  };
}

type Files = Awaited<ReturnType<typeof FilesetResolver.forVisionTasks>>;

/** The same model on the page itself (it pauses the page for a moment on each check). */
async function pageCounter(files: Files): Promise<Counter> {
  const d = await createObjectDetector(files, OBJECT_MODEL);
  return { count: async (video, at) => countObjects(d.detectForVideo(video, at)), close: () => d.close() };
}

async function load(prefer: Delegate): Promise<Vision | null> {
  let landmarker: FaceLandmarker | null = null;
  let counter: Counter | null = null;
  let faceDelegate: Delegate = prefer;
  try {
    const { FilesetResolver, FaceLandmarker } = await import("@mediapipe/tasks-vision");
    const files = await FilesetResolver.forVisionTasks(WASM);
    const make = async <T,>(build: (delegate: Delegate) => Promise<T>): Promise<[T, Delegate]> => {
      if (prefer === "CPU") return [await build("CPU"), "CPU"];
      try {
        return [await build("GPU"), "GPU"];
      } catch {
        return [await build("CPU"), "CPU"];
      }
    };
    [landmarker, faceDelegate] = await make((delegate) => FaceLandmarker.createFromOptions(files, {
      baseOptions: { modelAssetPath: FACE_MODEL, delegate },
      runningMode: "VIDEO",
      numFaces: 3,
      outputFaceBlendshapes: true,
      outputFacialTransformationMatrixes: true,
    }));
    counter = await workerCounter().catch((e: unknown) => {
      console.warn("[proctoring] object checks run on the page (no worker)", e);
      return pageCounter(files);
    }).catch(() => null); // faces still work without it
  } catch {
    landmarker?.close();
    return null;
  }
  const lm = landmarker;
  const objects = counter;
  return {
    faces: (video, at) => faceFrame(lm.detectForVideo(video, at)),
    objects: objects ? objects.count : null,
    delegate: faceDelegate,
    close: () => {
      lm.close();
      objects?.close();
    },
  };
}
