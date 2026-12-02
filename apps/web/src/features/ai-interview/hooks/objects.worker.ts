// Runs the object model off the page's main thread: EfficientDet-Lite2 takes about 0.3 s a frame on the CPU, which
// on the page itself made the interview stutter every other second. vision.ts sends frames as ImageBitmaps (moved,
// not copied) and gets counts back; nothing leaves the browser.
import { FilesetResolver, type ObjectDetector } from "@mediapipe/tasks-vision";
import { countObjects, createObjectDetector, type ObjectFrame } from "./objects";

export type ToWorker =
  | { type: "load"; wasm: string; model: string }
  | { type: "detect"; id: number; frame: ImageBitmap; at: number };
export type FromWorker =
  | { type: "loaded" }
  | { type: "failed"; message: string }
  | { type: "result"; id: number; found: ObjectFrame }
  | { type: "error"; id: number; message: string };

const scope = self as unknown as {
  import?: (url: string) => Promise<unknown>;
  onmessage: ((e: MessageEvent<ToWorker>) => void) | null;
  postMessage: (m: FromWorker) => void;
};
// A module worker can't importScripts, so MediaPipe loads its WASM glue with `self.import(url)` when that exists.
// Defined here so the bundler leaves the (runtime, cross-origin) URL alone.
scope.import = (url) => import(/* webpackIgnore: true */ /* turbopackIgnore: true */ url);

let detector: ObjectDetector | null = null;
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

scope.onmessage = async ({ data }) => {
  if (data.type === "load") {
    // Next's bundler starts this as a classic worker, where the classic WASM build loads with importScripts; a module
    // worker needs the ES-module build. Try the classic one first.
    const errors: string[] = [];
    for (const useModule of [false, true]) {
      try {
        const files = await FilesetResolver.forVisionTasks(data.wasm, useModule);
        detector = await createObjectDetector(files, data.model);
        return scope.postMessage({ type: "loaded" });
      } catch (e) {
        errors.push(reason(e));
      }
    }
    return scope.postMessage({ type: "failed", message: errors.join(" / ") });
  }
  try {
    if (!detector) throw new Error("The object model isn't loaded.");
    scope.postMessage({ type: "result", id: data.id, found: countObjects(detector.detectForVideo(data.frame, data.at)) });
  } catch (e) {
    scope.postMessage({ type: "error", id: data.id, message: reason(e) });
  } finally {
    data.frame.close();
  }
};
