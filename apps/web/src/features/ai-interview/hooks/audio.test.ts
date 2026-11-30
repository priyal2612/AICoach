import { describe, expect, it } from "vitest";
import { concat, downsample, rms, wavBytes } from "./audio";

describe("spoken-answer audio", () => {
  it("measures loudness", () => {
    expect(rms(new Float32Array(100))).toBe(0);
    expect(rms(new Float32Array(100).fill(0.5))).toBeCloseTo(0.5);
  });

  it("downsamples 48 kHz to 16 kHz", () => {
    const one_second = concat([new Float32Array(24000).fill(0.2), new Float32Array(24000).fill(0.2)]);
    const out = downsample(one_second, 48000);
    expect(out.length).toBe(16000);
    expect(out[100]).toBeCloseTo(0.2);
  });

  it("encodes a 16-bit mono WAV", () => {
    const wav = new Uint8Array(wavBytes(new Float32Array(16000)));
    expect(wav.length).toBe(44 + 32000);
    const ascii = (a: number, b: number) => String.fromCharCode(...wav.slice(a, b));
    expect([ascii(0, 4), ascii(8, 12), ascii(36, 40)]).toEqual(["RIFF", "WAVE", "data"]);
  });
});
