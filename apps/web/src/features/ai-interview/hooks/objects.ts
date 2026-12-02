// The object model (phones, books, people) and how its output is counted. Shared by objects.worker.ts, where it
// normally runs, and vision.ts, which runs it on the page itself when a worker can't start.
import type { FilesetResolver, ObjectDetector, ObjectDetectorResult } from "@mediapipe/tasks-vision";

export type ObjectFrame = { phones: number; books: number; people: number };
type Files = Awaited<ReturnType<typeof FilesetResolver.forVisionTasks>>;

// A phone held in hand can score low (webcam frames are softer than photos), so phones count from 0.4. With the 1-second
// minimum in use-camera-proctoring, a single frame is enough to count, so a one-frame mistake counts too.
export const OBJECT_SCORE = { "cell phone": 0.4, book: 0.5, person: 0.6 } as const;

export async function createObjectDetector(files: Files, model: string): Promise<ObjectDetector> {
  const { ObjectDetector } = await import("@mediapipe/tasks-vision");
  // Always on the CPU. The int8 model loads on the GPU without an error but its output there is noise (a photo of a
  // woman holding a phone: "boat 0.10, bed 0.06, elephant 0.06" on GPU, "person 0.86, cell phone 0.68" on CPU).
  return ObjectDetector.createFromOptions(files, {
    baseOptions: { modelAssetPath: model, delegate: "CPU" },
    runningMode: "VIDEO",
    maxResults: 8,
    scoreThreshold: Math.min(...Object.values(OBJECT_SCORE)),
    categoryAllowlist: Object.keys(OBJECT_SCORE),
  });
}

export function countObjects(res: ObjectDetectorResult): ObjectFrame {
  const found: ObjectFrame = { phones: 0, books: 0, people: 0 };
  for (const d of res.detections) {
    const top = d.categories[0];
    if (!top) continue;
    const label = top.categoryName as keyof typeof OBJECT_SCORE;
    if (!(label in OBJECT_SCORE) || top.score < OBJECT_SCORE[label]) continue;
    if (label === "cell phone") found.phones += 1;
    else if (label === "book") found.books += 1;
    else found.people += 1;
  }
  return found;
}
