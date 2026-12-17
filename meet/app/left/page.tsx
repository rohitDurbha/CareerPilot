import type { Metadata } from 'next';
import Link from 'next/link';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav } from '@/lib/CareerPilotNav';

export const metadata: Metadata = { title: 'CareerPilot interview finished' };

export default function LeftPage() {
  return (
    <div className={styles.page}>
      <CareerPilotNav />
      <main className={`${styles.content} ${styles.practice}`}>
        <h1 className={styles.title}>Your interview has ended</h1>
        <p className={styles.subtitle}>
          Go back to your <Link href="/dashboard">dashboard</Link> for another job, or{' '}
          <Link href="/practice">practice more questions</Link> in your browser.
        </p>
      </main>
    </div>
  );
}
