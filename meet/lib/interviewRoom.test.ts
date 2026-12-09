import { describe, expect, it } from 'vitest';
import {
  STATIC_DEMO_ROOM,
  cancelInterviewPath,
  interviewRoomFor,
  newInterviewRoom,
} from './interviewRoom';

describe('interview rooms', () => {
  it('gives every interview its own room name', () => {
    const names = new Set(Array.from({ length: 50 }, () => newInterviewRoom()));
    expect(names.size).toBe(50);
    for (const name of names) expect(name).toMatch(/^interview-[a-z0-9]{10}$/);
  });

  it('builds the name from the random bytes it is given', () => {
    const bytes = (out: Uint8Array) => {
      out.set([0, 1, 25, 26, 35, 36, 37, 71, 72, 255]);
      return out;
    };
    // 36 letters and digits, so byte 36 wraps back to 'a'.
    expect(newInterviewRoom(bytes)).toBe('interview-abz09ab9ad');
  });

  it('keeps the one prebuilt room in the static copy', () => {
    expect(interviewRoomFor(true)).toBe(STATIC_DEMO_ROOM);
    expect(interviewRoomFor(false)).toMatch(/^interview-/);
  });

  it('stops only the interviewer of the room being left', () => {
    expect(cancelInterviewPath('interview-abc')).toBe('/cancel_file1?room=interview-abc');
    expect(cancelInterviewPath('a b&c')).toBe('/cancel_file1?room=a%20b%26c');
  });
});
