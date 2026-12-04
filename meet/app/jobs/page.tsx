import type { Metadata } from 'next';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav } from '@/lib/CareerPilotNav';
import { SearchClient } from './SearchClient';

export const metadata: Metadata = {
  title: 'CareerPilot job search',
  description: 'Search public job boards and score your resume against each role.',
};

export default function JobsPage() {
  return (
    <div className={styles.page}>
      <CareerPilotNav current="jobs" />
      <main className={styles.content}>
        <SearchClient />
      </main>
    </div>
  );
}
