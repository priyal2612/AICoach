// Plays the interviewer's streamed voice as it arrives: raw 16-bit mono PCM (sample rate in X-Sample-Rate) from
// turns/<id>/speech/stream, scheduled piece after piece through Web Audio so there are no gaps. Speaking starts with
// the first piece (~0.3 s) instead of after the whole clip (~2 s).

export type StreamPlayback = {
  /** true once the last piece has finished playing; false if nothing played (stopped, empty or failed) */
  done: Promise<boolean>;
  /** how much has been spoken, 0-1 (estimated from the text until the stream has ended) */
  progress: () => number;
  stop: () => void;
};

/** Little-endian 16-bit samples to floats; an odd trailing byte is carried to the next piece. */
export function pcm16ToFloat(bytes: Uint8Array, carry: number | null): { samples: Float32Array; carry: number | null } {
  let data = bytes;
  if (carry !== null) {
    data = new Uint8Array(bytes.length + 1);
    data[0] = carry;
    data.set(bytes, 1);
  }
  const even = data.length - (data.length % 2);
  const samples = new Float32Array(even / 2);
  const view = new DataView(data.buffer, data.byteOffset, even);
  for (let i = 0; i < samples.length; i++) samples[i] = view.getInt16(i * 2, true) / 0x8000;
  return { samples, carry: data.length % 2 ? data[data.length - 1] : null };
}

export function playPcmStream(ctx: AudioContext, response: Response, estimatedSeconds: number,
                              onStart?: () => void, alsoTo?: AudioNode | null): StreamPlayback {
  const rate = Number(response.headers.get("X-Sample-Rate")) || 24000;
  const reader = response.body!.getReader();
  const sources: AudioBufferSourceNode[] = [];
  let startAt = 0;
  let next = 0;
  let total = 0;
  let ended = false;
  let stopped = false;
  let carry: number | null = null;

  const done = (async () => {
    try {
      for (;;) {
        const { value, done: finished } = await reader.read();
        if (stopped) return false;
        if (finished) break;
        const out = pcm16ToFloat(value, carry);
        carry = out.carry;
        if (!out.samples.length) continue;
        const buffer = ctx.createBuffer(1, out.samples.length, rate);
        buffer.getChannelData(0).set(out.samples);
        const source = ctx.createBufferSource();
        source.buffer = buffer;
        source.connect(ctx.destination);
        if (alsoTo) source.connect(alsoTo); // the recording (both sides of the interview)
        if (!startAt) {
          startAt = next = ctx.currentTime + 0.05;
          onStart?.(); // the first piece is about to be heard
        }
        next = Math.max(next, ctx.currentTime + 0.01); // a late piece starts now rather than in the past
        source.start(next);
        next += buffer.duration;
        total += buffer.duration;
        sources.push(source);
      }
    } catch {
      if (stopped) return false;
    }
    ended = true;
    if (!startAt) return false;
    await new Promise((resolve) => setTimeout(resolve, Math.max(0, (next - ctx.currentTime) * 1000)));
    return !stopped;
  })();

  return {
    done,
    progress: () => (startAt ? Math.min(1, Math.max(0, (ctx.currentTime - startAt) / (ended ? total : Math.max(total, estimatedSeconds)))) : 0),
    stop: () => {
      stopped = true;
      reader.cancel().catch(() => undefined);
      for (const s of sources) {
        try {
          s.stop();
        } catch {
          /* not started yet */
        }
      }
    },
  };
}
