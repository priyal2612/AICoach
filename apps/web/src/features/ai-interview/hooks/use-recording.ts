"use client";
// The candidate's recording (only with recording consent), made in the browser with MediaRecorder and uploaded in
// order, a piece every few seconds, while the interview runs. Ends with recordings/finish; if the tab closes
// first, the server keeps what arrived. Practice-grade: a candidate can cut it short, so it is not tamper-proof.
import { useEffect, useState } from "react";
import { ApiError } from "@/shared/api/client";
import { interviewApi } from "../api/interview-api";

export type RecordingStatus = "off" | "recording" | "stopped" | "failed";

const PIECE_MS = 5000;
const TYPES = ["video/webm;codecs=vp8,opus", "video/webm", "audio/webm;codecs=opus", "audio/webm"];

export function useRecording(sessionId: string, stream: MediaStream | null, enabled: boolean) {
  const [status, setStatus] = useState<RecordingStatus>("off");

  useEffect(() => {
    if (!enabled || !stream || typeof MediaRecorder === "undefined") return;
    const video = stream.getVideoTracks().length > 0;
    const mimeType = TYPES.filter((t) => video || t.startsWith("audio")).find((t) => MediaRecorder.isTypeSupported(t));
    const recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), videoBitsPerSecond: 600_000 });
    let seq = 0;
    let broken = false;
    let chain: Promise<unknown> = Promise.resolve();

    const upload = async (piece: Blob, n: number) => {
      for (let attempt = 0; attempt < 3 && !broken; attempt++) {
        try {
          await interviewApi.recordingChunk(sessionId, n, piece);
          return;
        } catch (e) {
          if (e instanceof ApiError && e.status !== 0 && e.status < 500) break; // no consent, ended, out of order
          await new Promise((r) => setTimeout(r, 1000 * (attempt + 1)));
        }
      }
      broken = true; // a missing piece makes the rest unplayable: stop sending
      setStatus("failed");
      if (recorder.state !== "inactive") recorder.stop();
    };

    recorder.ondataavailable = (e) => {
      if (!e.data.size || broken) return;
      const n = seq++;
      chain = chain.then(() => upload(e.data, n));
    };
    recorder.onstop = () => {
      chain = chain.then(() => (broken ? null : interviewApi.recordingFinish(sessionId).catch(() => null)));
      setStatus((s) => (s === "failed" ? s : "stopped"));
    };
    recorder.start(PIECE_MS);
    setStatus("recording");
    return () => {
      if (recorder.state !== "inactive") recorder.stop();
    };
  }, [enabled, sessionId, stream]);

  return status;
}
