// Where the POC keeps sessions, recordings and transcripts.
// With a bucket (POC_GCS_BUCKET, else OBJECT_STORE_BUCKET in AICoach/.env) everything goes to
// gs://<bucket>/<prefix>/<key>; credentials come from Application Default Credentials
// (`gcloud auth application-default login`, or GOOGLE_APPLICATION_CREDENTIALS). Without one it falls back to data/.

import fs from "node:fs";
import path from "node:path";
import { randomUUID } from "node:crypto";

export async function openStore({ bucket, prefix = "sarvam-poc", localDir, project }) {
  if (!bucket) return localStore(localDir);
  const { Storage } = await import("@google-cloud/storage");
  const b = new Storage(project ? { projectId: project } : {}).bucket(bucket);
  const file = (key) => b.file(`${prefix}/${key}`);
  return {
    where: `gs://${bucket}/${prefix}`,
    async write(key, data, contentType) {
      await file(key).save(data, { resumable: false, contentType });
    },
    async append(key, data, contentType) {
      const f = file(key);
      const [exists] = await f.exists();
      if (!exists) return f.save(data, { resumable: false, contentType });
      // GCS objects can't be appended to: upload the piece and compose it onto the end.
      const piece = b.file(`${f.name}.part-${randomUUID()}`);
      await piece.save(data, { resumable: false });
      try {
        await b.combine([f, piece], f);
      } finally {
        await piece.delete({ ignoreNotFound: true });
      }
    },
    async read(key) {
      const f = file(key);
      const [exists] = await f.exists();
      if (!exists) return null;
      const [buf] = await f.download();
      return buf;
    },
    async size(key) {
      const [meta] = await file(key).getMetadata();
      return Number(meta.size);
    },
  };
}

function localStore(dir) {
  const full = (key) => {
    const p = path.join(dir, key);
    fs.mkdirSync(path.dirname(p), { recursive: true });
    return p;
  };
  return {
    where: dir,
    async write(key, data) { fs.writeFileSync(full(key), data); },
    async append(key, data) { fs.appendFileSync(full(key), data); },
    async read(key) { const p = full(key); return fs.existsSync(p) ? fs.readFileSync(p) : null; },
    async size(key) { return fs.statSync(full(key)).size; },
  };
}

// One change at a time per key: a session's turn, latency and end posts read-modify-write the same object.
const queues = new Map();
export function serially(key, fn) {
  const run = (queues.get(key) || Promise.resolve()).then(fn, fn);
  const tail = run.catch(() => undefined);
  queues.set(key, tail);
  tail.then(() => { if (queues.get(key) === tail) queues.delete(key); });
  return run;
}
