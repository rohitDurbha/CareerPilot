'use client';

import Link from 'next/link';
import * as React from 'react';
import styles from '@/styles/CareerPilot.module.css';
import {
  buildQuestions,
  checkAnswer,
  clearPracticeJob,
  loadPracticeJob,
  savePracticeJob,
  summarize,
  typedSkills,
  wordCount,
  type Check,
  type PracticeJob,
} from '@/lib/practice';
import { useDictation, useReadAloud } from '@/lib/speech';

function sessionJobs(): Storage | undefined {
  try {
    return window.sessionStorage;
  } catch {
    return undefined;
  }
}

/** A job from the dashboard, or a role named in the address. */
function startingJob(): PracticeJob | null {
  const role = new URLSearchParams(window.location.search).get('role')?.trim().slice(0, 120);
  if (role) return { title: role, company: '', matched: [], missing: [] };
  return loadPracticeJob(sessionJobs());
}

export function PracticeClient() {
  const [job, setJob] = React.useState<PracticeJob | null | undefined>(undefined);
  const [round, setRound] = React.useState(0);

  React.useEffect(() => setJob(startingJob()), []);

  if (job === undefined) return <p className={styles.muted}>Getting your questions ready…</p>;
  if (job === null) {
    return (
      <RoleForm
        onStart={(chosen) => {
          savePracticeJob(chosen, sessionJobs());
          setRound(0);
          setJob(chosen);
        }}
      />
    );
  }
  return (
    <Round
      key={round}
      job={job}
      round={round}
      onAgain={() => setRound(round + 1)}
      onOtherRole={() => {
        clearPracticeJob(sessionJobs());
        window.history.replaceState(null, '', window.location.pathname);
        setJob(null);
      }}
    />
  );
}

function RoleForm({ onStart }: { onStart: (job: PracticeJob) => void }) {
  const onSubmit: React.FormEventHandler<HTMLFormElement> = (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const title = String(form.get('role') || '').trim();
    if (!title) return;
    onStart({
      title,
      company: String(form.get('company') || '').trim(),
      matched: typedSkills(String(form.get('skills') || '')),
      missing: [],
    });
  };
  return (
    <>
      <p className={styles.subtitle}>
        Answer six questions for a role by typing or speaking, and see what each answer is missing.
        To practice for a real opening, press Train on a job on your{' '}
        <Link href="/dashboard">dashboard</Link>.
      </p>
      <form className={`${styles.card} ${styles.form}`} onSubmit={onSubmit} data-practice="setup">
        <div className={styles.field}>
          <label htmlFor="role">Role</label>
          <input id="role" name="role" required maxLength={120} placeholder="Software Engineer" />
        </div>
        <div className={styles.row}>
          <div className={styles.field}>
            <label htmlFor="company">Company (optional)</label>
            <input id="company" name="company" maxLength={120} />
          </div>
          <div className={styles.field}>
            <label htmlFor="skills">Skills to be asked about (optional)</label>
            <input id="skills" name="skills" maxLength={400} placeholder="Python, SQL" />
          </div>
        </div>
        <button type="submit" className={styles.button}>
          Start practicing
        </button>
      </form>
    </>
  );
}

function Round({
  job,
  round,
  onAgain,
  onOtherRole,
}: {
  job: PracticeJob;
  round: number;
  onAgain: () => void;
  onOtherRole: () => void;
}) {
  const questions = React.useMemo(() => buildQuestions(job, round), [job, round]);
  const [answers, setAnswers] = React.useState<string[]>(() => questions.map(() => ''));
  const [index, setIndex] = React.useState(0);
  const [checks, setChecks] = React.useState<Check[] | null>(null);
  const heading = React.useRef<HTMLHeadingElement>(null);
  const voice = useReadAloud();
  const dictation = useDictation((said) => {
    setChecks(null);
    setAnswers((all) =>
      all.map((text, i) =>
        i === index ? `${text}${text && !/\s$/.test(text) ? ' ' : ''}${said}` : text,
      ),
    );
  });

  // Keyboard and screen reader users land on the new question, not the old button.
  React.useEffect(() => {
    if (index > 0) heading.current?.focus();
  }, [index]);

  const role = job.company ? `${job.title} at ${job.company}` : job.title;

  if (index >= questions.length) {
    const summary = summarize(questions, answers);
    return (
      <div data-practice="summary">
        <p className={styles.subtitle}>{role}</p>
        <section className={styles.card}>
          <h2 className={styles.practiceHeading} ref={heading} tabIndex={-1}>
            {summary.answered === 0
              ? 'You skipped every question'
              : `You answered ${summary.answered} of ${questions.length} questions`}
          </h2>
          {summary.answered > 0 && (
            <p className={styles.status}>
              Your answers passed {summary.passed} of {summary.total} checks.{' '}
              {summary.focus.length === 0 && 'Now try saying them out loud without reading.'}
            </p>
          )}
          {summary.focus.length > 0 && (
            <>
              <h3 className={styles.practiceSubheading}>Work on this next</h3>
              <ul className={styles.practiceFocus}>
                {summary.focus.map((tip) => (
                  <li key={tip}>{tip}</li>
                ))}
              </ul>
            </>
          )}
          <div className={styles.actions}>
            <button type="button" className={styles.button} onClick={onAgain}>
              Practice again with new questions
            </button>
            <button
              type="button"
              className={`${styles.button} ${styles.secondary}`}
              onClick={onOtherRole}
            >
              Choose another role
            </button>
          </div>
        </section>
        <ol className={styles.practiceReview}>
          {questions.map((question, i) => (
            <li key={question.id} className={styles.opening}>
              <strong>{question.text}</strong>
              {answers[i].trim() ? (
                <>
                  <p className={styles.practiceAnswer}>{answers[i].trim()}</p>
                  <CheckList checks={checkAnswer(question, answers[i])} />
                </>
              ) : (
                <p className={styles.muted}>Skipped</p>
              )}
            </li>
          ))}
        </ol>
        <p className={styles.muted}>
          Your answers are only on this page and are gone when you leave it. Copy anything you want
          to keep.
        </p>
      </div>
    );
  }

  const question = questions[index];
  const answer = answers[index];
  const empty = !answer.trim();

  const next = () => {
    dictation.stop();
    voice.stop();
    setChecks(null);
    setIndex(index + 1);
  };

  return (
    <div data-practice="question">
      <p className={styles.subtitle}>{role}</p>
      <section className={styles.card}>
        <p className={styles.muted}>
          Question {index + 1} of {questions.length}
        </p>
        <h2 className={styles.practiceHeading} id="question" ref={heading} tabIndex={-1}>
          {question.text}
        </h2>
        {voice.supported && (
          <button
            type="button"
            className={styles.toggle}
            onClick={() => (voice.speaking ? voice.stop() : voice.speak(question.text))}
          >
            {voice.speaking ? 'Stop reading' : 'Read it to me'}
          </button>
        )}
        <textarea
          className={styles.practiceInput}
          aria-labelledby="question"
          rows={8}
          value={answer}
          onChange={(event) => {
            const { value } = event.target;
            setChecks(null);
            setAnswers((all) => all.map((text, i) => (i === index ? value : text)));
          }}
          placeholder="Answer the way you would say it in the interview"
        />
        <p className={styles.muted}>
          {wordCount(answer)} {wordCount(answer) === 1 ? 'word' : 'words'}
          {dictation.listening && ', listening…'}
        </p>
        {dictation.error && (
          <p className={`${styles.status} ${styles.error}`} role="alert">
            {dictation.error}
          </p>
        )}
        {checks && (
          <div role="status" data-practice-feedback>
            <CheckList checks={checks} />
          </div>
        )}
        <div className={styles.actions}>
          {checks ? (
            <button type="button" className={styles.button} onClick={next} data-practice-next>
              {index + 1 === questions.length ? 'See how it went' : 'Next question'}
            </button>
          ) : (
            <button
              type="button"
              className={styles.button}
              // The last spoken words arrive after Stop, so checking waits for them.
              disabled={empty || dictation.listening}
              onClick={() => setChecks(checkAnswer(question, answer))}
              data-practice-check
            >
              Check my answer
            </button>
          )}
          {dictation.supported && (
            <button
              type="button"
              className={`${styles.button} ${styles.secondary}`}
              onClick={() => {
                voice.stop();
                if (dictation.listening) dictation.stop();
                else dictation.start();
              }}
            >
              {dictation.listening ? 'Stop speaking' : 'Speak my answer'}
            </button>
          )}
          {empty && (
            <button type="button" className={styles.toggle} onClick={next}>
              Skip
            </button>
          )}
        </div>
      </section>
      <p className={styles.muted}>
        The feedback is a set of simple checks that run in this page, and CareerPilot never receives
        your answers.
        {dictation.supported &&
          ' If you speak, your browser turns it into text, and some browsers use their own online service for that.'}
      </p>
      <button type="button" className={styles.toggle} onClick={onOtherRole}>
        Choose another role
      </button>
    </div>
  );
}

function CheckList({ checks }: { checks: Check[] }) {
  return (
    <ul className={styles.practiceChecks}>
      {checks.map((item) => (
        <li key={item.kind} className={item.ok ? styles.matched : styles.missing}>
          <span aria-hidden="true">{item.ok ? '✓' : '→'}</span>
          <span>{item.text}</span>
        </li>
      ))}
    </ul>
  );
}
