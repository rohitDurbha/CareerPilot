import Link from 'next/link';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav, type CareerPilotSection } from '@/lib/CareerPilotNav';

/** The full deploy, where the interview room runs with LiveKit. */
export const FULL_DEMO_URL = 'https://careerpilot-meet.vercel.app';

/**
 * Shown in the static GitHub Pages copy in place of the interview room, which
 * needs LiveKit and a server to sign its tokens.
 */
export function StaticDemoNotice({ current }: { current?: CareerPilotSection }) {
  return (
    <div className={styles.page}>
      <CareerPilotNav current={current} />
      <main className={styles.content}>
        <div className={`${styles.card} ${styles.narrow}`} data-static-demo="room-notice">
          <h1 className={styles.title}>Mock interview room</h1>
          <p className={styles.muted}>
            This is the static demo of CareerPilot, so the live interview room is not part of it.
            The room needs LiveKit and runs on the full deploy at{' '}
            <a href={FULL_DEMO_URL}>{FULL_DEMO_URL.replace('https://', '')}</a>.
          </p>
          <p className={styles.muted}>
            The <Link href="/jobs">job search</Link> and the{' '}
            <Link href="/dashboard">dashboard</Link> work here with three sample jobs, and you can{' '}
            <Link href="/practice">practice an interview</Link> in your browser.
          </p>
        </div>
      </main>
    </div>
  );
}
