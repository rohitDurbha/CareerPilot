// Copied to app/page.tsx by scripts/build-static-demo.mjs for the static copy.
import type { Metadata } from 'next';
import { StaticDemoNotice } from '@/static-demo/StaticDemoNotice';

export const metadata: Metadata = { title: 'CareerPilot static demo' };

export default function StaticHomePage() {
  return <StaticDemoNotice current="room" />;
}
