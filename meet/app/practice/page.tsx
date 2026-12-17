import type { Metadata } from 'next';
import styles from '@/styles/CareerPilot.module.css';
import { CareerPilotNav } from '@/lib/CareerPilotNav';
import { PracticeClient } from './PracticeClient';

export const metadata: Metadata = {
  title: 'CareerPilot interview practice',
  description: 'Practice interview questions for a job, with feedback on every answer.',
};

export default function PracticePage() {
  return (
    <div className={styles.page}>
      <CareerPilotNav current="practice" />
      <main className={`${styles.content} ${styles.practice}`}>
        <h1 className={styles.title}>Interview practice</h1>
        <PracticeClient />
      </main>
    </div>
  );
}
