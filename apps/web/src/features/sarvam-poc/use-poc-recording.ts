"use client";
// POC copy of ai-interview's useRecording: MediaRecorder pieces every 2 s, uploaded in order - here to the POC
// server (GCS: recording/<company>_<role>_recording_<date>_<id6>.webm) instead of an interview session.
// Recorded at the camera's own resolution (up to 1080p), with a bitrate high enough to keep it HD.
import { useEffect, useState } from "react";
import type { RecordingStatus } from "@/features/ai-interview/hooks/use-recording";

const PIECE_MS = 2000; // ~2 MB at 1080p: well under request-size limits on the way to the POC server
const TYPES = [
  "video/webm;codecs=vp9,opus",
  "video/webm;codecs=vp8,opus",
  "video/webm;codecs=h264,opus",
  "video/webm",
  "audio/webm;codecs=opus",
  "audio/webm",
];

// Bitrate for the camera's resolution (similar to what a screen/camera recorder uses for HD).
function videoBitrate(height: number) {
  if (height >= 1080) return 8_000_000;
  if (height >= 720) return 5_000_000;
  if (height >= 480) return 2_500_000;
  return 1_000_000;
}

export type RecordingQuality = { width: number; height: number; fps: number; mbps: number } | null;

export function usePocRecording(sessionId: string, stream: MediaStream | null, enabled: boolean) {
  const [status, setStatus] = useState<RecordingStatus>("off");
  const [quality, setQuality] = useState<RecordingQuality>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null); // the recording's 0:00, for proctoring times

  useEffect(() => {
    if (!enabled || !stream || typeof MediaRecorder === "undefined") return;
    const track = stream.getVideoTracks()[0];
    const settings = track?.getSettings() ?? {};
    const height = settings.height ?? 0;
    const bits = videoBitrate(height);
    const mimeType = TYPES.filter((t) => track || t.startsWith("audio")).find((t) => MediaRecorder.isTypeSupported(t));
    const recorder = new MediaRecorder(stream, {
      ...(mimeType ? { mimeType } : {}),
      ...(track ? { videoBitsPerSecond: bits } : {}),
      audioBitsPerSecond: 128_000,
    });
    if (track) setQuality({ width: settings.width ?? 0, height, fps: Math.round(settings.frameRate ?? 0), mbps: bits / 1_000_000 });
    console.info("[sarvam poc] recording", mimeType, settings.width, "x", height, `${bits / 1e6} Mbps`);
    let seq = 0;
    let broken = false;
    let chain: Promise<unknown> = Promise.resolve();

    const upload = async (piece: Blob, n: number) => {
      for (let attempt = 0; attempt < 3 && !broken; attempt++) {
        const r = await fetch(`/poc-api/sarvam/api/sessions/${sessionId}/recording/${n}`, { method: "POST", body: piece }).catch(() => null);
        if (r?.ok) return;
        if (r && r.status < 500) break; // out of order: the rest would be unplayable
        await new Promise((res) => setTimeout(res, 1000 * (attempt + 1)));
      }
      broken = true;
      setStatus("failed");
      if (recorder.state !== "inactive") recorder.stop();
    };

    recorder.ondataavailable = (e) => {
      if (!e.data.size || broken) return;
      const n = seq++;
      chain = chain.then(() => upload(e.data, n));
    };
    // "stopped" only once the last piece is uploaded (checking the recording afterwards needs all of it)
    recorder.onstop = () => { void chain.then(() => setStatus((s) => (s === "failed" ? s : "stopped"))); };
    recorder.start(PIECE_MS);
    setStartedAt(Date.now());
    setStatus("recording");
    return () => {
      if (recorder.state !== "inactive") recorder.stop();
    };
  }, [enabled, sessionId, stream]);

  return { status, quality, startedAt };
}
