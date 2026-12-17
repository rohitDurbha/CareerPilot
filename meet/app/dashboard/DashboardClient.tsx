'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import * as React from 'react';
import styles from '@/styles/CareerPilot.module.css';
import { JobCard } from '@/lib/JobCards';
import { interviewRoomFor } from '@/lib/interviewRoom';
import { areSampleJobs, byScore, jobDescription, jobTitle, type Job } from '@/lib/jobs';
import {
  DEFAULT_PREFS,
  fetchLatestJobs,
  loadPrefs,
  startInterviewAgents,
  type SearchPrefs,
} from '@/lib/jobsClient';
import { practiceJobFrom, savePracticeJob } from '@/lib/practice';
import { clearMatches, loadMatches, type SavedMatches } from '@/lib/savedMatches';

function sessionJobs(): Storage | undefined {
  try {
    return window.sessionStorage;
  } catch {
    return undefined;
  }
}

function browserStorage(): Storage | undefined {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

type Jobs = { state: 'loading' } | { state: 'ready'; jobs: Job[] } | { state: 'failed' };

export function DashboardClient() {
  const router = useRouter();
  const [prefs, setPrefs] = React.useState<SearchPrefs>(DEFAULT_PREFS);
  const [jobs, setJobs] = React.useState<Jobs>({ state: 'loading' });
  // The visitor's own last search, which comes before anything on the backend.
  const [own, setOwn] = React.useState<SavedMatches | null>(null);
  const [cleared, setCleared] = React.useState(0);
  const [training, setTraining] = React.useState<Job | null>(null);

  React.useEffect(() => {
    const storage = browserStorage();
    const saved = loadMatches(storage);
    setOwn(saved);
    if (saved) {
      setPrefs(saved.prefs);
      setJobs({ state: 'ready', jobs: [...saved.jobs].sort(byScore) });
      return;
    }
    setPrefs(loadPrefs(storage, new URLSearchParams(window.location.search)));

    let active = true;
    fetchLatestJobs()
      .then((list) => active && setJobs({ state: 'ready', jobs: [...list].sort(byScore) }))
      .catch(() => active && setJobs({ state: 'failed' }));
    return () => {
      active = false;
    };
  }, [cleared]);

  const onClear = () => {
    clearMatches(browserStorage());
    setJobs({ state: 'loading' });
    setCleared((count) => count + 1);
  };

  const onTrain = async (job: Job) => {
    setTraining(job);
    // A room of its own, so this interview never meets another visitor's.
    const room = interviewRoomFor();
    let interviewer = false;
    try {
      interviewer = await startInterviewAgents(jobTitle(job), jobDescription(job), room);
    } catch (error) {
      console.error('Could not start the interviewer', error);
    }
    if (interviewer) {
      router.push(`/rooms/${room}`);
      return;
    }
    // Nobody would be in the room, so practice for the same job in the browser.
    const saved = savePracticeJob(practiceJobFrom(job), sessionJobs());
    router.push(saved ? '/practice' : `/practice?role=${encodeURIComponent(jobTitle(job))}`);
  };

  // Without a search of their own, a visitor sees what others last found.
  const recent = !own && jobs.state === 'ready' && jobs.jobs.length > 0;
  const samples = !own && jobs.state === 'ready' && areSampleJobs(jobs.jobs);

  return (
    <>
      <h1 className={styles.title}>
        {samples ? 'Sample job matches' : recent ? 'Recent openings' : 'Your job matches'}
      </h1>
      {samples ? (
        <p className={styles.sampleNote} data-matches="samples">
          These are made up jobs that show what the dashboard looks like.{' '}
          <Link href="/jobs">Search with your resume</Link> to see your own matches here.
        </p>
      ) : recent ? (
        <p className={styles.sampleNote} data-matches="recent">
          These are openings from recent searches. <Link href="/jobs">Search with your resume</Link>{' '}
          to see how well you match.
        </p>
      ) : (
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
      )}
      {own && (
        <p className={styles.muted} data-matches="own">
          Live openings from your search on{' '}
          {new Date(own.savedAt).toLocaleDateString(undefined, { dateStyle: 'medium' })}, kept only
          in this browser.{' '}
          <button type="button" className={styles.toggle} onClick={onClear}>
            Clear them
          </button>
        </p>
      )}

      {jobs.state === 'loading' && <p className={styles.muted}>Fetching your job matches…</p>}
      {jobs.state === 'failed' && (
        <div className={styles.notice} role="alert" data-dashboard="error">
          Your job matches could not be loaded. Please try again in a moment.
        </div>
      )}
      {jobs.state === 'ready' && jobs.jobs.length === 0 && (
        <div className={styles.card} data-dashboard="empty">
          <p className={styles.status}>
            {own ? 'No live openings fit your last search.' : 'No matching jobs yet.'}
          </p>
          <p className={styles.muted}>
            {own ? 'Try a broader role or location on the ' : 'Run a search from the '}
            <Link href="/jobs">job search page</Link> and your scored matches will show up here.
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
