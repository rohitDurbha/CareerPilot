import type { Metadata } from 'next';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav } from '@/lib/CareerPilotNav';
import { DashboardClient } from './DashboardClient';

export const metadata: Metadata = {
  title: 'CareerPilot dashboard',
  description: 'Your scored job matches, with a mock interview for each role.',
};

export default function DashboardPage() {
  return (
    <div className={styles.page}>
      <CareerPilotNav current="dashboard" />
      <main className={styles.content}>
        <DashboardClient />
      </main>
      <footer className={styles.footer}>
        Jobs from public company job boards, scored with Groq.
      </footer>
    </div>
  );
}
