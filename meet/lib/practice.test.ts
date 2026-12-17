import { describe, expect, it } from 'vitest';
import {
  MAX_WORDS,
  buildQuestions,
  checkAnswer,
  clearPracticeJob,
  loadPracticeJob,
  names,
  practiceJobFrom,
  savePracticeJob,
  spokenLength,
  summarize,
  typedSkills,
  type CheckKind,
  type PracticeJob,
} from './practice';

const JOB: PracticeJob = {
  title: 'Backend Engineer',
  company: 'Stripe',
  matched: ['Python', 'SQL', 'AWS'],
  missing: ['Kafka', 'Go'],
};
const BARE: PracticeJob = { title: 'Nurse', company: '', matched: [], missing: [] };

const GOOD = `When our nightly reports kept failing I rebuilt the loader in Python so it could pick up
where it stopped. I started by reading a month of logs, then split the job into small steps and wrote
tests for each one. The team reviewed it with me and we shipped it in two weeks. As a result the
reports have been on time since March, and nobody has been paged for them at night.`;

const ok = (kind: CheckKind, skill: string, answer: string) =>
  checkAnswer({ id: 'q', text: '', checks: [kind], skill, company: skill }, answer)[0].ok;

describe('buildQuestions', () => {
  it('asks six questions about the job, its skills and the gap', () => {
    const questions = buildQuestions(JOB);
    expect(questions).toHaveLength(6);
    expect(questions[0].text).toContain('Backend Engineer role at Stripe');
    expect(questions[1].skill).toBe('Python');
    expect(questions[2].skill).toBe('SQL');
    expect(questions[3].text).toContain('Kafka');
    expect(questions[5].text).toContain('Why Stripe');
  });

  it('still asks six when only a role is known, without naming a company or skill', () => {
    for (const round of [0, 1, 2, 3]) {
      const questions = buildQuestions(BARE, round);
      expect(questions).toHaveLength(6);
      expect(new Set(questions.map((q) => q.text)).size).toBe(6);
      expect(questions.map((q) => q.text).join(' ')).not.toMatch(/undefined| at \.|asks for \./);
      expect(questions.some((q) => q.checks.includes('skill'))).toBe(false);
    }
  });

  it('changes the questions when practising again', () => {
    const [first, second] = [buildQuestions(JOB, 0), buildQuestions(JOB, 1)];
    expect(second[1].skill).toBe('AWS');
    expect(second[3].skill).toBe('Go');
    expect(second[4].text).not.toBe(first[4].text);
  });

  it('never asks about the same skill twice in a round', () => {
    for (const matched of [['Python'], ['Python', 'SQL'], JOB.matched]) {
      for (const round of [0, 1, 2, 3, 4]) {
        const skills = buildQuestions({ ...JOB, matched }, round).flatMap((q) => q.skill ?? []);
        expect(new Set(skills).size).toBe(skills.length);
      }
    }
  });
});

describe('checkAnswer', () => {
  it('passes a specific answer on every check', () => {
    const results = checkAnswer(buildQuestions(JOB)[1], GOOD);
    expect(results.map((r) => r.kind)).toEqual(['length', 'skill', 'example', 'result', 'fillers']);
    expect(results.filter((r) => !r.ok)).toEqual([]);
  });

  it('says what a vague answer is missing', () => {
    const results = checkAnswer(buildQuestions(JOB)[1], 'I am a hard worker and a quick learner.');
    expect(results.filter((r) => !r.ok).map((r) => r.kind)).toEqual([
      'length',
      'skill',
      'example',
      'result',
    ]);
  });

  it('flags an answer that runs on', () => {
    expect(ok('length', '', 'word '.repeat(MAX_WORDS))).toBe(true);
    expect(ok('length', '', 'word '.repeat(MAX_WORDS + 1))).toBe(false);
  });

  it('tells a plan from a claim', () => {
    expect(ok('plan', '', 'I would start by reading your runbooks.')).toBe(true);
    expect(ok('plan', '', "I'd pair with the team on a small service.")).toBe(true);
    expect(ok('plan', '', 'I am sure it would be fine.')).toBe(false);
  });

  it('counts filler words but allows a few', () => {
    expect(ok('fillers', '', 'Um, so I, uh, built it.')).toBe(true);
    expect(ok('fillers', '', 'Um, you know, it was, uh, basically fine.')).toBe(false);
  });
});

describe('names', () => {
  it('matches whole names with symbols in them', () => {
    expect(names('We moved it to C++ last year.', 'C++')).toBe(true);
    expect(names('I used node.js', 'Node.js')).toBe(true);
    expect(names('Mostly JavaScript', 'Java')).toBe(false);
    expect(names('I write C++', 'C')).toBe(false);
    expect(names('anything', '')).toBe(false);
  });
});

describe('summarize', () => {
  it('leaves skipped questions out and names what was missed most', () => {
    const questions = buildQuestions(JOB);
    const summary = summarize(questions, ['', GOOD, 'SQL is nice.', '', '', '']);
    expect(summary.answered).toBe(2);
    expect(summary.total).toBe(10);
    expect(summary.passed).toBe(7);
    expect(summary.focus).toHaveLength(2);
  });

  it('handles a round where everything was skipped', () => {
    expect(summarize(buildQuestions(JOB), [])).toEqual({
      answered: 0,
      passed: 0,
      total: 0,
      focus: [],
    });
  });
});

describe('the job handed to the practice page', () => {
  const memory = () => {
    const data = new Map<string, string>();
    return {
      getItem: (key: string) => data.get(key) ?? null,
      setItem: (key: string, value: string) => void data.set(key, value),
      removeItem: (key: string) => void data.delete(key),
    };
  };

  it('keeps the title, company and skills, and can be cleared', () => {
    const storage = memory();
    const job = practiceJobFrom({
      jobTitle: '  Backend   Engineer ',
      companyName: 'Stripe',
      matchedSkills: ['Python'],
      missingSkills: ['Kafka', 3],
    });
    expect(job).toEqual({ ...JOB, matched: ['Python'], missing: ['Kafka'] });
    expect(savePracticeJob(job, storage)).toBe(true);
    expect(loadPracticeJob(storage)).toEqual(job);
    clearPracticeJob(storage);
    expect(loadPracticeJob(storage)).toBeNull();
  });

  it('leaves the company out when the job has none', () => {
    expect(practiceJobFrom({ jobTitle: 'Nurse' })).toEqual(BARE);
  });

  it('ignores storage that is blocked or holds something else', () => {
    const blocked = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    };
    expect(savePracticeJob(JOB, blocked)).toBe(false);
    expect(loadPracticeJob(blocked)).toBeNull();
    expect(loadPracticeJob({ getItem: () => '{"title": 4}' })).toBeNull();
    expect(loadPracticeJob({ getItem: () => 'not json' })).toBeNull();
  });
});

it('reads typed skills', () => {
  expect(typedSkills(' Python, sql,, SQL ,React ')).toEqual(['Python', 'sql', 'React']);
  expect(typedSkills('')).toEqual([]);
});

it('says how long an answer takes to say', () => {
  expect(spokenLength(1)).toBe('about 5 seconds');
  expect(spokenLength(70)).toBe('about 30 seconds');
  expect(spokenLength(140)).toBe('about 1 minute');
  expect(spokenLength(210)).toBe('about 1.5 minutes');
});
