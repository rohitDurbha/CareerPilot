import type { Metadata } from 'next';
import Link from 'next/link';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav } from '@/lib/CareerPilotNav';

export const metadata: Metadata = { title: 'CareerPilot page not found' };

// Next.js draws its own 404 page on a white background, while the LiveKit theme on
// <body> turns all text white, so a mistyped or old link showed an empty page.
export default function NotFound() {
  return (
    <div className={styles.page}>
      <CareerPilotNav />
      <main className={`${styles.content} ${styles.practice}`} data-not-found>
        <h1 className={styles.title}>We could not find that page</h1>
        <p className={styles.subtitle}>
          The link may be old or mistyped. You can <Link href="/jobs">search for jobs</Link>,
          open your <Link href="/dashboard">dashboard</Link> or{' '}
          <Link href="/practice">practice an interview</Link>.
        </p>
      </main>
    </div>
  );
}
