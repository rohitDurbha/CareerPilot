'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import * as React from 'react';
import styles from '@/styles/CareerPilot.module.css';
import { JobCard } from '@/lib/JobCards';
import { interviewRoomFor } from '@/lib/interviewRoom';
import { byScore, jobDescription, jobTitle, type Job } from '@/lib/jobs';
import {
  DEFAULT_PREFS,
  fetchLatestJobs,
  loadPrefs,
  startInterviewAgents,
  type SearchPrefs,
} from '@/lib/jobsClient';

type Jobs = { state: 'loading' } | { state: 'ready'; jobs: Job[] } | { state: 'failed' };

export function DashboardClient() {
  const router = useRouter();
  const [prefs, setPrefs] = React.useState<SearchPrefs>(DEFAULT_PREFS);
  const [jobs, setJobs] = React.useState<Jobs>({ state: 'loading' });
  const [training, setTraining] = React.useState<Job | null>(null);

  React.useEffect(() => {
    let storage: Storage | undefined;
    try {
      storage = window.localStorage;
    } catch {
      storage = undefined;
    }
    setPrefs(loadPrefs(storage, new URLSearchParams(window.location.search)));

    let active = true;
    fetchLatestJobs()
      .then((list) => active && setJobs({ state: 'ready', jobs: [...list].sort(byScore) }))
      .catch(() => active && setJobs({ state: 'failed' }));
    return () => {
      active = false;
    };
  }, []);

  const onTrain = async (job: Job) => {
    setTraining(job);
    // A room of its own, so this interview never meets another visitor's.
    const room = interviewRoomFor();
    try {
      await startInterviewAgents(jobTitle(job), jobDescription(job), room);
    } catch (error) {
      // The room still opens, and it explains anything missing when you join.
      console.error('Could not start the interviewer', error);
    }
    router.push(`/rooms/${room}`);
  };

  return (
    <>
      <h1 className={styles.title}>Your job matches</h1>
      <div className={styles.prefs}>
        <div>
          <span className={styles.prefLabel}>Looking for</span>
          <span className={styles.prefValue}>{prefs.keyword}</span>
        </div>
        <div>
          <span className={styles.prefLabel}>Location</span>
          <span className={styles.prefValue}>{prefs.location}</span>
        </div>
      </div>

      {jobs.state === 'loading' && <p className={styles.muted}>Fetching your job matches…</p>}
      {jobs.state === 'failed' && (
        <div className={styles.notice} role="alert" data-dashboard="error">
          Your job matches could not be loaded. Please try again in a moment.
        </div>
      )}
      {jobs.state === 'ready' && jobs.jobs.length === 0 && (
        <div className={styles.card} data-dashboard="empty">
          <p className={styles.status}>No matching jobs yet.</p>
          <p className={styles.muted}>
            Run a search from the <Link href="/jobs">job search page</Link> and your scored matches
            will show up here.
          </p>
        </div>
      )}
      {jobs.state === 'ready' && jobs.jobs.length > 0 && (
        <ul className={styles.jobs} data-dashboard="jobs">
          {jobs.jobs.map((job, index) => (
            <JobCard
              key={job.jobId || `${index}`}
              job={job}
              onTrain={onTrain}
              training={training === job}
            />
          ))}
        </ul>
      )}
    </>
  );
}
