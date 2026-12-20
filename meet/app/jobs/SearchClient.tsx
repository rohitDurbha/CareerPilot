'use client';

import Link from 'next/link';
import * as React from 'react';
import styles from '@/styles/CareerPilot.module.css';
import { OpeningsList } from '@/lib/JobCards';
import { resumeSizeProblem, searchMessage, type JobBoardsResponse } from '@/lib/jobs';
import {
  dashboardHref,
  fetchOpenings,
  matchOpenings,
  savePrefs,
  submitSearch,
  type SearchPrefs,
} from '@/lib/jobsClient';
import { saveMatches, withScores } from '@/lib/savedMatches';

type Openings =
  | { state: 'idle' }
  | { state: 'loading' }
  | { state: 'ready'; data: JobBoardsResponse }
  | { state: 'failed' };

function browserStorage(): Storage | undefined {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

export function SearchClient() {
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState<{ text: string; ok: boolean } | null>(null);
  const [searched, setSearched] = React.useState<SearchPrefs | null>(null);
  const [done, setDone] = React.useState(false);
  const [openings, setOpenings] = React.useState<Openings>({ state: 'idle' });

  const onSubmit: React.FormEventHandler<HTMLFormElement> = async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const prefs = {
      keyword: String(form.get('keyword') || '').trim(),
      location: String(form.get('location') || '').trim(),
    };
    const resume = form.get('resume');
    if (!(resume instanceof File) || resume.size === 0) {
      setMessage({ text: 'Choose your resume file first.', ok: false });
      return;
    }
    // Checked here so a large file is never uploaded twice just to be refused.
    const tooLarge = resumeSizeProblem(resume.size);
    if (tooLarge) {
      setMessage({ text: tooLarge, ok: false });
      return;
    }

    setBusy(true);
    setDone(false);
    setSearched(prefs);
    setMessage({ text: 'Searching live openings and matching your resume…', ok: true });

    // Real postings from the public job boards, ranked by the skills the
    // resume names. The plain openings stand in when the match is not
    // available, as in the static copy, which has no backend to read the PDF.
    setOpenings({ state: 'loading' });
    const matching = matchOpenings(prefs, resume, resume.name)
      .then((data) => {
        setOpenings({ state: 'ready', data });
        return data.jobs || [];
      })
      .catch(async () => {
        try {
          const data = await fetchOpenings(prefs.keyword, prefs.location);
          setOpenings({ state: 'ready', data });
        } catch {
          setOpenings({ state: 'failed' });
        }
        return null;
      });
    const scoring = submitSearch(prefs, resume, resume.name).then(
      (outcome) => ({ outcome, reason: '' }),
      (error) => ({
        outcome: null,
        reason: error instanceof Error ? error.message : 'The backend could not be reached.',
      }),
    );

    const [matches, { outcome, reason }] = await Promise.all([matching, scoring]);
    const storage = browserStorage();
    // Only a search that read the resume replaces the matches on the dashboard.
    const kept =
      matches !== null && saveMatches(prefs, withScores(matches, outcome?.scores ?? []), storage);
    if (kept || outcome) savePrefs(prefs, storage);
    setDone(kept || outcome !== null);
    setMessage(searchMessage({ matches: matches?.length ?? null, kept, outcome, reason }));
    setBusy(false);
  };

  return (
    <div className={`${styles.card} ${styles.narrow}`}>
      <h1 className={styles.title}>Tell us what you are looking for</h1>
      <p className={styles.subtitle}>
        We use your role, location and resume to find open roles and score how well you match each
        one.
      </p>
      <form className={styles.form} onSubmit={onSubmit}>
        <div className={styles.field}>
          <label htmlFor="keyword">Role you want</label>
          <input
            id="keyword"
            name="keyword"
            placeholder="Software Engineer or Data Analyst"
            required
          />
        </div>
        <div className={styles.row}>
          <div className={styles.field}>
            <label htmlFor="location">Location</label>
            <input id="location" name="location" placeholder="San Jose, CA or Remote" required />
          </div>
          <div className={styles.field}>
            <label htmlFor="resume">Resume (PDF)</label>
            <input id="resume" name="resume" type="file" accept=".pdf,application/pdf" required />
          </div>
        </div>
        <div className={styles.actions}>
          <button type="submit" className={styles.button} disabled={busy}>
            {busy ? 'Working…' : 'Get jobs'}
          </button>
          {done && searched && (
            <Link
              className={`${styles.button} ${styles.secondary}`}
              href={dashboardHref(searched)}
              data-search="dashboard"
            >
              Go to dashboard
            </Link>
          )}
        </div>
        {message && (
          <p className={`${styles.status} ${message.ok ? styles.ok : styles.error}`} role="status">
            {message.text}
          </p>
        )}
      </form>
      {openings.state !== 'idle' && searched && (
        <section className={styles.openings} aria-live="polite">
          <h2>Live openings</h2>
          {openings.state === 'loading' && (
            <p className={styles.muted}>Matching your resume against live openings…</p>
          )}
          {openings.state === 'failed' && (
            <p className={styles.muted}>Live openings are not available here right now.</p>
          )}
          {openings.state === 'ready' && (
            <OpeningsList
              data={openings.data}
              keyword={searched.keyword}
              location={searched.location}
            />
          )}
        </section>
      )}
    </div>
  );
}
