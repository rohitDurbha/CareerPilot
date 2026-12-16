'use client';

import * as React from 'react';
import styles from '@/styles/CareerPilot.module.css';
import {
  MAX_OPENINGS,
  SHORT_DESCRIPTION,
  breakdown,
  jobCompany,
  jobDescription,
  jobLocation,
  jobTitle,
  openingMatch,
  openingsSummary,
  overallScore,
  resumeSkillsSummary,
  skillMatchLabel,
  postedLabel,
  safeLink,
  scoreClass,
  scoreSummary,
  skillList,
  truncate,
  type Job,
  type JobBoardsResponse,
} from './jobs';

/** The match score with its weighted parts, skills and summary. */
export function JobScore({ job }: { job: Job }) {
  const score = overallScore(job);
  const parts = breakdown(job);
  // Without a resume score, the skill match from /match_openings stands in.
  const match = score === null ? openingMatch(job) : null;
  const matched = skillList(job.matchedSkills);
  const missing = skillList(job.missingSkills);
  const summary = scoreSummary(job);
  return (
    <div className={`${styles.score} ${styles[scoreClass(match ? match.score : score)]}`}>
      <div className={styles.scoreTotal}>
        {match ? skillMatchLabel(match) : score === null ? 'Not scored' : `${score}%`}
      </div>
      {parts.length > 0 && (
        <ul className={styles.scoreParts}>
          {parts.map((part) => (
            <li
              key={part.key}
              className={styles.scorePart}
              title={`${part.label} counts for ${part.weight}% of the score`}
            >
              <span className={styles.scorePartLabel}>{part.label}</span>
              <span className={styles.scoreBar}>
                <span
                  className={`${styles.scoreBarFill} ${styles[scoreClass(part.score)]}`}
                  style={{ width: `${part.score}%` }}
                />
              </span>
              <span className={styles.scorePartValue}>{part.score}</span>
            </li>
          ))}
        </ul>
      )}
      {matched.length > 0 && (
        <div className={`${styles.skills} ${styles.matched}`}>Has {matched.join(', ')}</div>
      )}
      {missing.length > 0 && (
        <div className={`${styles.skills} ${styles.missing}`}>Missing {missing.join(', ')}</div>
      )}
      {summary && <div className={styles.summary}>{summary}</div>}
    </div>
  );
}

function Description({ text }: { text: string }) {
  const [open, setOpen] = React.useState(false);
  const long = text.length > SHORT_DESCRIPTION;
  return (
    <>
      <p className={styles.description}>
        {open || !long ? text : truncate(text, SHORT_DESCRIPTION)}
      </p>
      {long && (
        <button type="button" className={styles.toggle} onClick={() => setOpen(!open)}>
          {open ? 'Show less' : 'Show more'}
        </button>
      )}
    </>
  );
}

/** One scored job on the dashboard, with Apply and Train buttons. */
export function JobCard({
  job,
  onTrain,
  training,
}: {
  job: Job;
  onTrain: (job: Job) => void;
  training: boolean;
}) {
  const link = safeLink(job.companyUrl || job.url);
  return (
    <li className={styles.job}>
      <div>
        <h2 className={styles.jobTitle}>{jobTitle(job)}</h2>
        <p className={styles.jobMeta}>
          {[jobCompany(job), jobLocation(job), postedLabel(job.publishedAt)]
            .filter(Boolean)
            .join(' · ')}
        </p>
        <Description text={jobDescription(job)} />
        <div className={styles.actions}>
          {link && (
            <a className={styles.button} href={link} target="_blank" rel="noopener noreferrer">
              Apply
            </a>
          )}
          <button
            type="button"
            className={`${styles.button} ${styles.secondary}`}
            onClick={() => onTrain(job)}
            disabled={training}
          >
            {training ? 'Opening room…' : 'Train'}
          </button>
        </div>
      </div>
      <JobScore job={job} />
    </li>
  );
}

/** Live openings from the public job boards, linking to each posting. */
export function OpeningsList({
  data,
  keyword,
  location,
}: {
  data: JobBoardsResponse;
  keyword: string;
  location: string;
}) {
  const jobs = (data.jobs || []).slice(0, MAX_OPENINGS);
  const resumeLine = resumeSkillsSummary(data);
  return (
    <>
      <p className={styles.muted}>{openingsSummary(data, keyword, location)}</p>
      {resumeLine && <p className={styles.muted}>{resumeLine}</p>}
      <ul className={styles.openingsList}>
        {jobs.map((job, index) => {
          const href = safeLink(job.companyUrl, true);
          const meta = [job.companyName, job.location, postedLabel(job.publishedAt)]
            .filter(Boolean)
            .join(' · ');
          const match = openingMatch(job);
          return (
            <li key={job.jobId || `${index}`} className={styles.opening}>
              {href ? (
                <a
                  className={styles.openingTitle}
                  href={href}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {job.jobTitle || 'Untitled role'}
                </a>
              ) : (
                <span className={styles.openingTitle}>{job.jobTitle || 'Untitled role'}</span>
              )}
              <span className={styles.openingMeta}>{meta}</span>
              {match && (
                <div className={styles.openingMatch}>
                  <span className={`${styles.openingScore} ${styles[scoreClass(match.score)]}`}>
                    {skillMatchLabel(match)}
                  </span>
                  {match.matched.length > 0 && (
                    <span className={`${styles.skills} ${styles.matched}`}>
                      Has {match.matched.join(', ')}
                    </span>
                  )}
                  {match.missing.length > 0 && (
                    <span className={`${styles.skills} ${styles.missing}`}>
                      Missing {match.missing.join(', ')}
                    </span>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}
