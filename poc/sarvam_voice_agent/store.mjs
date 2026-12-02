// Where the POC keeps sessions, recordings, transcripts and proctoring reports: always a GCS bucket, never local disk.
// The bucket is POC_GCS_BUCKET, else OBJECT_STORE_BUCKET in AICoach/.env; objects go to gs://<bucket>/<prefix>/<key>.
// Credentials come from Application Default Credentials (`gcloud auth application-default login`, or
// GOOGLE_APPLICATION_CREDENTIALS). Without a bucket the server refuses to start.
//
// Each interview's files are named <kind>/<company>_<role>_<kind>_<YYYYMMDD-HHMM>_<id6>.<ext> (fileKey below), e.g.
// recording/apollo-hospitals_staff-nurse_recording_20261202-1530_k3f9a2.webm.

import { randomUUID } from "node:crypto";

export async function openStore({ bucket, prefix = "sarvam-poc", project }) {
  if (!bucket) {
    throw new Error("No GCS bucket: set OBJECT_STORE_BUCKET (or POC_GCS_BUCKET) in AICoach/.env. "
      + "The POC never saves files on local disk.");
  }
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

// "Apollo Hospitals" -> "apollo-hospitals"; empty -> the fallback.
export function slug(text, fallback) {
  const s = String(text || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40).replace(/-+$/g, "");
  return s || fallback;
}

// The date part of a name, in the server's local time: 20261202-1530.
export function stamp(date = new Date()) {
  const p = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}${p(date.getMonth() + 1)}${p(date.getDate())}-${p(date.getHours())}${p(date.getMinutes())}`;
}

// names: { company, role, date } as saved when the interview opened (slugs already); id: the session id.
export function fileKey(names, id, kind, ext) {
  const ref = String(id).replace(/[^a-zA-Z0-9]/g, "").slice(-6);
  return `${kind}/${names.company}_${names.role}_${kind}_${names.date}_${ref}.${ext}`;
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
