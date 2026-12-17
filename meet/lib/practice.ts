/**
 * A written or dictated practice interview that runs entirely in the browser.
 *
 * The voice interviewer needs LiveKit and a share of the Groq free tier. This
 * round needs neither, so Train works for every visitor of the hosted demo.
 * Questions come from the job's title, company and the skills its posting
 * names, and the feedback is a short list of plain checks on the text, never a
 * score that pretends to judge the person.
 */
import { jobCompany, jobTitle, skillList, type Job } from './jobs';

export interface PracticeJob {
  title: string;
  /** Empty when the visitor typed a role instead of choosing a job. */
  company: string;
  matched: string[];
  missing: string[];
}

export type CheckKind = 'length' | 'skill' | 'example' | 'result' | 'plan' | 'company' | 'fillers';

export interface Question {
  id: string;
  text: string;
  /** What the answer is checked for, in the order it is shown. */
  checks: CheckKind[];
  skill?: string;
  company?: string;
}

export interface Check {
  kind: CheckKind;
  ok: boolean;
  text: string;
}

const JOB_KEY = 'cp_practice';
const MAX_TEXT = 120;
/** About 25 seconds and two and a quarter minutes of speech. */
export const MIN_WORDS = 60;
export const MAX_WORDS = 320;
const WORDS_PER_MINUTE = 140;
const MAX_FILLERS = 3;

const clean = (value: unknown) =>
  typeof value === 'string' ? value.replace(/\s+/g, ' ').trim().slice(0, MAX_TEXT) : '';

export function practiceJobFrom(job: Job): PracticeJob {
  const named = Boolean(job.companyName || job.company_name);
  return {
    title: clean(jobTitle(job)),
    company: named ? clean(jobCompany(job)) : '',
    matched: skillList(job.matchedSkills).map(clean),
    missing: skillList(job.missingSkills).map(clean),
  };
}

/** Read skills typed with commas between them, dropping blanks and repeats. */
export function typedSkills(text: string): string[] {
  const seen = new Set<string>();
  return skillList(
    text
      .split(',')
      .map(clean)
      .filter((skill) => {
        const key = skill.toLowerCase();
        if (!key || seen.has(key)) return false;
        seen.add(key);
        return true;
      }),
  );
}

/** Hand a job to the practice page, or return false when the browser refuses. */
export function savePracticeJob(job: PracticeJob, storage?: Pick<Storage, 'setItem'>): boolean {
  try {
    if (!storage) return false;
    storage.setItem(JOB_KEY, JSON.stringify(job));
    return true;
  } catch {
    return false;
  }
}

export function loadPracticeJob(storage?: Pick<Storage, 'getItem'>): PracticeJob | null {
  try {
    const saved = JSON.parse(storage?.getItem(JOB_KEY) || 'null');
    const title = clean(saved?.title);
    if (!title) return null;
    return {
      title,
      company: clean(saved.company),
      matched: skillList(saved.matched).map(clean),
      missing: skillList(saved.missing).map(clean),
    };
  } catch {
    return null;
  }
}

export function clearPracticeJob(storage?: Pick<Storage, 'removeItem'>): void {
  try {
    storage?.removeItem(JOB_KEY);
  } catch {
    // Storage is blocked, so nothing was saved in it either.
  }
}

const SKILL_QUESTIONS = [
  (skill: string) =>
    `This role asks for ${skill}. Walk me through something you built or improved with it.`,
  (skill: string) =>
    `What is the hardest problem you have solved using ${skill}, and how did you get there?`,
  (skill: string) =>
    `Tell me about a decision you made while working with ${skill} that you would make differently today.`,
];

const PROJECT_QUESTIONS = [
  'Pick the project you are proudest of. What was the goal, and what part did you do yourself?',
  'Tell me about a project that did not go to plan. What did you do about it?',
  'Describe a piece of work where you had to learn something quickly. How did it turn out?',
];

const TEAM_QUESTIONS = [
  'Tell me about a time you disagreed with someone on your team. How did you settle it?',
  'Tell me about a time you had more to do than time allowed. How did you choose what came first?',
  'Tell me about feedback that was hard to hear. What did you change afterwards?',
];

/** Pick from a list by round, so practising again brings different questions. */
const pick = <T>(list: T[], round: number): T => list[round % list.length];

/** The six questions of one round. A later round changes the wording and the skills. */
export function buildQuestions(job: PracticeJob, round = 0): Question[] {
  const at = job.company ? ` at ${job.company}` : '';
  const questions: Question[] = [
    {
      id: 'intro',
      text: `Tell me about yourself and what makes you a fit for the ${job.title} role${at}.`,
      checks: ['length', 'example', 'fillers'],
    },
  ];

  const first = job.matched.length ? job.matched[(round * 2) % job.matched.length] : '';
  const second = job.matched.length > 1 ? job.matched[(round * 2 + 1) % job.matched.length] : '';
  [first, second].forEach((skill, index) => {
    if (skill && !(index === 1 && skill === first)) {
      questions.push({
        id: `skill-${index + 1}`,
        text: pick(SKILL_QUESTIONS, round + index)(skill),
        checks: ['length', 'skill', 'example', 'result', 'fillers'],
        skill,
      });
    } else {
      questions.push({
        id: `project-${index + 1}`,
        text: pick(PROJECT_QUESTIONS, round + index),
        checks: ['length', 'example', 'result', 'fillers'],
      });
    }
  });

  const gap = job.missing.length ? pick(job.missing, round) : '';
  questions.push(
    gap
      ? {
          id: 'gap',
          text: `The posting also names ${gap}. How close have you come to it, and how would you get up to speed in your first month?`,
          checks: ['length', 'skill', 'plan', 'fillers'],
          skill: gap,
        }
      : {
          id: 'gap',
          text: 'What is the biggest gap between your experience and this role, and how would you close it?',
          checks: ['length', 'plan', 'fillers'],
        },
    {
      id: 'team',
      text: pick(TEAM_QUESTIONS, round),
      checks: ['length', 'example', 'result', 'fillers'],
    },
    {
      id: 'why',
      text: job.company
        ? `Why ${job.company}, and what would you want to have finished here after six months?`
        : 'Why this kind of role, and what would you want to have finished after six months?',
      checks: job.company
        ? ['length', 'company', 'plan', 'fillers']
        : ['length', 'plan', 'fillers'],
      company: job.company || undefined,
    },
  );
  return questions;
}

export function wordCount(text: string): number {
  return text.trim() ? text.trim().split(/\s+/).length : 0;
}

/** How long the answer takes to say, in words a person would use. */
export function spokenLength(words: number): string {
  const seconds = Math.round(((words / WORDS_PER_MINUTE) * 60) / 5) * 5;
  if (seconds < 60) return `about ${Math.max(5, seconds)} seconds`;
  const minutes = Math.round(seconds / 30) / 2;
  return `about ${minutes} ${minutes === 1 ? 'minute' : 'minutes'}`;
}

/** True when the text names the phrase as whole words, whatever its case. */
export function names(text: string, phrase: string): boolean {
  const body = phrase
    .trim()
    .replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    .replace(/\s+/g, '\\s+');
  return body !== '' && new RegExp(`(?<![a-z0-9+#])${body}(?![a-z0-9+#])`, 'i').test(text);
}

// "I led", "I quickly rebuilt" or "we shipped". Regular verbs end in -ed, and
// the irregular ones people use about work are listed.
const DID =
  /\b(?:I|we)\s+(?:(?:also|then|first|later|personally|\w+ly)\s+)?(?:\w{2,}ed|built|rebuilt|led|wrote|rewrote|ran|made|took|found|set|cut|brought|taught|chose|got|began|went|put|gave|kept|grew|drew|dealt|spoke|met|won|sent|spent|broke|did|had)\b/i;
const NUMBER =
  /\d|\b(?:two|three|four|five|six|seven|eight|nine|ten|dozen|hundreds?|thousands?|millions?|half|twice|double[ds]?|percent)\b/i;
const OUTCOME =
  /\b(?:as a result|so that|which meant|in the end|result(?:s|ed)?|reduc(?:ed|ing)|increas(?:ed|ing)|improv(?:ed|ing)|saved|grew|faster|fewer|launched|shipped|adopted|fixed|resolved)\b/i;
const PLAN =
  /\b(?:(?:I'd|I would|I will|I'll|I plan to|I want to|my plan)\b.*\b(?:learn|read|build|practi[cs]e|ask|pair|start|take|study|ship|finish|work|set|own|improve|write|launch|talk|deliver|review|complete|have)|(?:learning|studying|practi[cs]ing|taking a course)\b)/is;
const FILLER = /\b(?:um+|uh+|erm|you know|kind of|sort of|basically|literally|i guess)\b/gi;

function check(kind: CheckKind, question: Question, answer: string): Check {
  switch (kind) {
    case 'length': {
      const words = wordCount(answer);
      const said = `${words} ${words === 1 ? 'word' : 'words'}, ${spokenLength(words)} out loud`;
      if (words < MIN_WORDS) {
        return { kind, ok: false, text: `Short at ${said}. Add the situation and what you did.` };
      }
      if (words > MAX_WORDS) {
        return { kind, ok: false, text: `Long at ${said}. Try to finish within two minutes.` };
      }
      return { kind, ok: true, text: `Good length at ${said}.` };
    }
    case 'skill': {
      const ok = names(answer, question.skill || '');
      return {
        kind,
        ok,
        text: ok
          ? `Talks about ${question.skill} by name.`
          : `Never says ${question.skill}, which is what the question is about.`,
      };
    }
    case 'company': {
      const ok = names(answer, question.company || '');
      return {
        kind,
        ok,
        text: ok
          ? `Says something about ${question.company}.`
          : `Never mentions ${question.company}. Name one thing about them that drew you in.`,
      };
    }
    case 'example': {
      const ok = DID.test(answer);
      return {
        kind,
        ok,
        text: ok
          ? 'Says what you did.'
          : 'Add a real example in the past tense, such as "I built" or "I led".',
      };
    }
    case 'result': {
      const ok = NUMBER.test(answer) || OUTCOME.test(answer);
      return {
        kind,
        ok,
        text: ok
          ? 'Says how it turned out.'
          : 'Finish with the result, with a number if you have one.',
      };
    }
    case 'plan': {
      const ok = PLAN.test(answer);
      return {
        kind,
        ok,
        text: ok
          ? 'Says what you would do next.'
          : 'Say what you would actually do, such as "I would start by".',
      };
    }
    case 'fillers': {
      const count = (answer.match(FILLER) || []).length;
      const ok = count <= MAX_FILLERS;
      return {
        kind,
        ok,
        text: ok
          ? 'Few filler words.'
          : `${count} filler words such as "um" or "you know". Pause instead.`,
      };
    }
  }
}

export function checkAnswer(question: Question, answer: string): Check[] {
  return question.checks.map((kind) => check(kind, question, answer));
}

const FOCUS: Record<CheckKind, string> = {
  length: 'Aim for one to two minutes an answer.',
  skill: 'Say the skill you were asked about by name.',
  company: 'Look up one thing about the company and mention it.',
  example: 'Build each answer around one thing you did yourself.',
  result: 'End each story with what changed because of you.',
  plan: 'Be concrete about your next steps.',
  fillers: 'Slow down and pause where a filler word would go.',
};

export interface Summary {
  answered: number;
  passed: number;
  total: number;
  /** Up to two things to work on, the most often missed first. */
  focus: string[];
}

export function summarize(questions: Question[], answers: string[]): Summary {
  const missed = new Map<CheckKind, number>();
  let answered = 0;
  let passed = 0;
  let total = 0;
  questions.forEach((question, index) => {
    const answer = answers[index] || '';
    if (!answer.trim()) return;
    answered += 1;
    for (const result of checkAnswer(question, answer)) {
      total += 1;
      if (result.ok) passed += 1;
      else missed.set(result.kind, (missed.get(result.kind) || 0) + 1);
    }
  });
  const focus = [...missed.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, 2)
    .map(([kind]) => FOCUS[kind]);
  return { answered, passed, total, focus };
}
