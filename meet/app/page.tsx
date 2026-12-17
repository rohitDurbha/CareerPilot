import type { Metadata } from 'next';
import Link from 'next/link';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav } from '@/lib/CareerPilotNav';
import { readLiveKitServerConfig } from '@/lib/livekitServerConfig';

export const metadata: Metadata = { title: 'CareerPilot interview room' };

// The keys are read when the page is asked for, so saving them needs no new build.
export const dynamic = 'force-dynamic';

export default function InterviewHomePage() {
  const live = readLiveKitServerConfig().ok;
  return (
    <div className={styles.page}>
      <CareerPilotNav current="room" />
      <main className={`${styles.content} ${styles.practice}`}>
        <h1 className={styles.title}>Mock interviews</h1>
        <p className={styles.subtitle}>
          Pick a job from your matches and practice the interview before the real one.
        </p>
        <section className={styles.card}>
          <h2 className={styles.practiceHeading}>Practice in your browser</h2>
          <p className={styles.status}>
            Six questions about the role, answered by typing or speaking, with feedback on each
            answer. It needs no account.
          </p>
          <div className={styles.actions}>
            <Link className={styles.button} href="/practice">
              Start practicing
            </Link>
          </div>
        </section>
        <section
          className={`${styles.card} ${styles.roomCard}`}
          data-live-room={live ? 'on' : 'off'}
        >
          <h2 className={styles.practiceHeading}>Talk to the AI interviewer</h2>
          <p className={styles.status}>
            {live
              ? 'A live voice interview about one job. Press Train on a job on your dashboard, and the interviewer joins you in a room of your own. There are only a few interviews each day.'
              : 'The live voice interview is not switched on for this demo yet. Until it is, Train on your dashboard opens the practice for that job.'}
          </p>
          <div className={styles.actions}>
            <Link className={`${styles.button} ${styles.secondary}`} href="/dashboard">
              Open my dashboard
            </Link>
          </div>
        </section>
      </main>
      <footer className={styles.footer}>
        The interview room is built on{' '}
        <a href="https://github.com/livekit/meet" rel="noopener">
          LiveKit Meet
        </a>
        .
      </footer>
    </div>
  );
}
