import { Track } from 'livekit-client';

/**
 * The interviewer's face. It is the CC0 MPFB avatar from the TalkingHead
 * project, shrunk with scripts/shrink_avatar.py. See public/avatars/README.md.
 */
export const AVATAR_URL = '/avatars/interviewer.glb';

/** Audio quieter than this counts as silence, so line noise keeps the mouth shut. */
export const SILENCE_LEVEL = 0.01;

/** The loudness at which the mouth is fully open. */
const FULL_LEVEL = 0.2;

/** How much of the gap to close each frame while opening and while closing. */
const ATTACK = 0.6;
const RELEASE = 0.25;

/** Root mean square loudness of time domain samples between -1 and 1. */
export function audioLevel(samples: Float32Array): number {
  if (samples.length === 0) {
    return 0;
  }
  let sum = 0;
  for (let i = 0; i < samples.length; i++) {
    sum += samples[i] * samples[i];
  }
  return Math.sqrt(sum / samples.length);
}

/**
 * Mouth opening for the next frame, between 0 and 1. It follows the voice
 * quickly when it gets louder and relaxes more slowly, which reads as speech
 * rather than flapping.
 */
export function nextMouthOpen(current: number, level: number): number {
  const target =
    level <= SILENCE_LEVEL
      ? 0
      : Math.min(1, (level - SILENCE_LEVEL) / (FULL_LEVEL - SILENCE_LEVEL));
  const rate = target > current ? ATTACK : RELEASE;
  const next = current + (target - current) * rate;
  return next < 0.001 ? 0 : Math.min(1, next);
}

type PublicationLike = {
  source: Track.Source;
  track?: { mediaStreamTrack: MediaStreamTrack };
};

type ParticipantLike = {
  isAgent: boolean;
  trackPublications: Map<string, PublicationLike>;
};

/** The subscribed microphone track of the first agent in the room, if any. */
export function findInterviewerAudio(
  participants: Iterable<ParticipantLike>,
): MediaStreamTrack | undefined {
  for (const participant of participants) {
    if (!participant.isAgent) {
      continue;
    }
    for (const publication of participant.trackPublications.values()) {
      if (publication.source === Track.Source.Microphone && publication.track) {
        return publication.track.mediaStreamTrack;
      }
    }
  }
  return undefined;
}
