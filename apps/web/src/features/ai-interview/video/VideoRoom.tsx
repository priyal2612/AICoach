"use client";
// Voice and video interviews. The interviewer is voice-only. In a video interview the candidate's own camera is the
// centre of the page (large, with a REC mark while it is being recorded); the question, what was heard and the
// controls sit underneath it. The camera is also the recording (if agreed) and proctoring signals (if agreed).
import { useEffect, useRef } from "react";
import { Badge } from "@/shared/components/ui";
import type { Session } from "../api/interview-api";
import { useCameraProctoring, type FaceCheck } from "../hooks/use-camera-proctoring";
import { useProctoring } from "../hooks/use-proctoring";
import { useRecording } from "../hooks/use-recording";
import { useVoiceInterview } from "../hooks/use-voice-interview";
import { LiveRoom } from "../live/LiveRoom";

type Props = { session: Session; onUpdate: (s: Session) => void };

function RecordingBadge({ status }: { status: ReturnType<typeof useRecording> }) {
  if (status === "recording") return <Badge tone="rose">● recording</Badge>;
  if (status === "failed") return <Badge tone="amber">recording stopped (upload failed)</Badge>;
  return null;
}

// Over the video while it is being recorded.
function RecMark() {
  return (
    <span className="absolute left-3 top-3 flex items-center gap-1.5 rounded-md bg-black/60 px-2 py-1 text-xs font-semibold tracking-wider text-white"
      role="status" aria-label="Recording">
      <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-red-500" />
      REC
    </span>
  );
}

// The face count runs in this browser only; where the browser has no face detector, say so instead of pretending.
function FaceCheckBadge({ status }: { status: FaceCheck }) {
  if (status === "on") return <Badge tone="indigo">face check on</Badge>;
  if (status === "unavailable") return <Badge>face check not supported in this browser</Badge>;
  return null;
}

export function VideoRoom({ session, onUpdate }: Props) {
  const c = session.config;
  const voice = useVoiceInterview(session, onUpdate, true);
  const recording = useRecording(session.id, voice.recordStream, c.recording_enabled);
  const proctoring = useProctoring(session.id, c.proctoring_enabled);
  const preview = useRef<HTMLVideoElement>(null);
  const faceCheck = useCameraProctoring({ proctoring, enabled: c.proctoring_enabled, stream: voice.stream,
    hasCamera: voice.hasCamera, video: preview });

  useEffect(() => {
    if (preview.current) preview.current.srcObject = voice.hasCamera ? voice.stream : null;
  }, [voice.stream, voice.hasCamera]);

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <div className="relative overflow-hidden rounded-2xl bg-black shadow-lg ring-1 ring-white/10">
        <video ref={preview} muted playsInline autoPlay className="aspect-video w-full -scale-x-100 object-cover" aria-label="Your camera" />
        {!voice.hasCamera && (
          <p className="absolute inset-0 flex items-center justify-center text-sm text-white/60">
            {voice.state === "idle" ? "Your camera appears here when you start." : "Camera off - continuing with audio."}
          </p>
        )}
        {recording === "recording" && <RecMark />}
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        {recording === "failed" && <RecordingBadge status={recording} />}
        {c.proctoring_enabled && <Badge tone="amber">proctored (you agreed)</Badge>}
        {c.proctoring_enabled && <FaceCheckBadge status={faceCheck} />}
      </div>
      <LiveRoom voice={voice} withCamera />
    </div>
  );
}

export function VoiceRoom({ session, onUpdate }: Props) {
  const voice = useVoiceInterview(session, onUpdate, false);
  const recording = useRecording(session.id, voice.recordStream, session.config.recording_enabled);
  return (
    <div className="mx-auto max-w-4xl">
      <LiveRoom voice={voice} withCamera={false} />
      <div className="mt-2"><RecordingBadge status={recording} /></div>
    </div>
  );
}
