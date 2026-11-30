import { describe, expect, it } from 'vitest';
import { Track } from 'livekit-client';
import {
  AVATAR_URL,
  audioLevel,
  findInterviewerAudio,
  nextMouthOpen,
  SILENCE_LEVEL,
} from './avatarLipSync';

function tone(amplitude: number, length = 512) {
  return Float32Array.from({ length }, (_, i) => amplitude * Math.sin(i / 4));
}

describe('audioLevel', () => {
  it('is zero for silence and grows with loudness', () => {
    expect(audioLevel(new Float32Array(256))).toBe(0);
    expect(audioLevel(tone(0.5))).toBeGreaterThan(audioLevel(tone(0.1)));
  });

  it('is zero for an empty buffer', () => {
    expect(audioLevel(new Float32Array(0))).toBe(0);
  });
});

describe('nextMouthOpen', () => {
  it('keeps the mouth closed below the silence level', () => {
    expect(nextMouthOpen(0, SILENCE_LEVEL / 2)).toBe(0);
  });

  it('opens quickly when the interviewer speaks', () => {
    expect(nextMouthOpen(0, audioLevel(tone(0.3)))).toBeGreaterThan(0.3);
  });

  it('closes gradually after speech stops, never jumping straight to zero', () => {
    const closing = nextMouthOpen(0.8, 0);
    expect(closing).toBeLessThan(0.8);
    expect(closing).toBeGreaterThan(0);
  });

  it('never opens the mouth past fully open', () => {
    expect(nextMouthOpen(1, 1)).toBeLessThanOrEqual(1);
  });
});

describe('findInterviewerAudio', () => {
  const mediaTrack = { kind: 'audio' } as MediaStreamTrack;
  const microphone = {
    source: Track.Source.Microphone,
    track: { mediaStreamTrack: mediaTrack },
  };

  it('returns the agent microphone track', () => {
    const participants = [
      { isAgent: false, trackPublications: new Map([['a', microphone]]) },
      { isAgent: true, trackPublications: new Map([['b', microphone]]) },
    ];
    expect(findInterviewerAudio(participants)).toBe(mediaTrack);
  });

  it('ignores people and agents whose audio is not subscribed yet', () => {
    const unsubscribed = { source: Track.Source.Microphone, track: undefined };
    const participants = [
      { isAgent: false, trackPublications: new Map([['a', microphone]]) },
      { isAgent: true, trackPublications: new Map([['b', unsubscribed]]) },
    ];
    expect(findInterviewerAudio(participants)).toBeUndefined();
  });
});

it('loads the avatar from the room itself', () => {
  expect(AVATAR_URL).toBe('/avatars/interviewer.glb');
});
