// Copied to app/rooms/test-room/page.tsx by scripts/build-static-demo.mjs for the static copy.
import type { Metadata } from 'next';
import { StaticDemoNotice } from '@/static-demo/StaticDemoNotice';

export const metadata: Metadata = { title: 'CareerPilot interview room' };

export default function StaticRoomPage() {
  return <StaticDemoNotice current="room" />;
}
