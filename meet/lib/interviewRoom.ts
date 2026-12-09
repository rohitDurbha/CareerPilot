import { isStaticDemo } from './staticDemo';

/**
 * Every Train click opens its own LiveKit room, so two visitors of the hosted
 * demo never share a room or an interviewer. The backend accepts names of
 * lowercase letters, digits and dashes (ROOM_NAME in Project/backend.py).
 */

/** The static GitHub Pages copy only has this one prebuilt notice page. */
export const STATIC_DEMO_ROOM = 'test-room';

const ALPHABET = 'abcdefghijklmnopqrstuvwxyz0123456789';
const ID_LENGTH = 10;

type RandomBytes = (out: Uint8Array) => Uint8Array;

const cryptoBytes: RandomBytes = (out) => crypto.getRandomValues(out);

export function newInterviewRoom(randomBytes: RandomBytes = cryptoBytes): string {
  const bytes = randomBytes(new Uint8Array(ID_LENGTH));
  let id = '';
  for (const byte of bytes) id += ALPHABET[byte % ALPHABET.length];
  return `interview-${id}`;
}

export function interviewRoomFor(staticDemo: boolean = isStaticDemo()): string {
  return staticDemo ? STATIC_DEMO_ROOM : newInterviewRoom();
}

/** The backend call that stops the interviewer of one room. */
export function cancelInterviewPath(room: string): string {
  return `/cancel_file1?room=${encodeURIComponent(room)}`;
}
