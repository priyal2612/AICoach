import { describe, expect, it } from "vitest";
import { pcm16ToFloat } from "./pcm-stream";

describe("streamed voice decoding", () => {
  it("turns 16-bit little-endian samples into floats", () => {
    const { samples, carry } = pcm16ToFloat(new Uint8Array([0x00, 0x40, 0x00, 0xc0]), null); // 16384, -16384
    expect(Array.from(samples)).toEqual([0.5, -0.5]);
    expect(carry).toBeNull();
  });

  it("carries an odd byte into the next piece", () => {
    const first = pcm16ToFloat(new Uint8Array([0x00, 0x40, 0x00]), null);
    expect(first.samples.length).toBe(1);
    expect(first.carry).toBe(0x00);
    const second = pcm16ToFloat(new Uint8Array([0xc0]), first.carry);
    expect(Array.from(second.samples)).toEqual([-0.5]);
    expect(second.carry).toBeNull();
  });
});
