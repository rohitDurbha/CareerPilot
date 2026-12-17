import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  dashboardHref,
  fetchLatestJobs,
  fetchOpenings,
  loadPrefs,
  matchOpenings,
  savePrefs,
  searchOutcome,
  startInterviewAgents,
  submitSearch,
} from './jobsClient';

function answer(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status }));
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe('backend calls', () => {
  it('reads the latest jobs from the configured backend', async () => {
    vi.stubEnv('NEXT_PUBLIC_CAREERPILOT_API_URL', 'https://demo.example/api/');
    const fetchImpl = vi.fn(() => answer({ count: 1, jobs: [{ jobId: 'mock-1001' }] }));
    const jobs = await fetchLatestJobs(fetchImpl);
    expect(fetchImpl).toHaveBeenCalledWith('https://demo.example/api/latest_jobs');
    expect(jobs).toEqual([{ jobId: 'mock-1001' }]);
  });

  it('fails when the backend answers with an error status', async () => {
    await expect(fetchLatestJobs(() => answer({ error: 'down' }, 503))).rejects.toThrow('503');
  });

  it('fills in counts the job board answer left out', async () => {
    vi.stubEnv('NEXT_PUBLIC_CAREERPILOT_API_URL', 'https://demo.example/api');
    const fetchImpl = vi.fn(() => answer({ jobs: [{ jobTitle: 'A' }, { jobTitle: 'B' }] }));
    const data = await fetchOpenings('Engineer', 'Remote', fetchImpl);
    expect(fetchImpl).toHaveBeenCalledWith(
      'https://demo.example/api/job_boards?keyword=Engineer&location=Remote&limit=10',
    );
    expect(data).toEqual({ count: 2, total: 2, jobs: [{ jobTitle: 'A' }, { jobTitle: 'B' }] });
  });

  it('posts the resume to be matched against live openings', async () => {
    vi.stubEnv('NEXT_PUBLIC_CAREERPILOT_API_URL', 'https://demo.example/api');
    const fetchImpl = vi.fn((_url: string, _init?: RequestInit) =>
      answer({ jobs: [{ jobTitle: 'A', skillMatch: 50 }], resumeSkills: ['Python'] }),
    );
    const data = await matchOpenings(
      { keyword: 'Engineer', location: 'Remote' },
      new Blob(['%PDF'], { type: 'application/pdf' }),
      'resume.pdf',
      fetchImpl,
    );
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toBe('https://demo.example/api/match_openings');
    expect(init?.method).toBe('POST');
    const form = init?.body as FormData;
    expect(form.get('keyword')).toBe('Engineer');
    expect(form.get('limit')).toBe('10');
    expect((form.get('resume') as File).name).toBe('resume.pdf');
    expect(data).toEqual({
      count: 1,
      total: 1,
      jobs: [{ jobTitle: 'A', skillMatch: 50 }],
      resumeSkills: ['Python'],
    });
  });

  it('fails a resume match the backend refused, so the page can fall back', async () => {
    const call = matchOpenings({ keyword: '', location: '' }, new Blob(['x']), 'resume.pdf', () =>
      answer({ error: 'Upload your resume as a PDF' }, 400),
    );
    await expect(call).rejects.toThrow('400');
  });

  it('posts the search with the resume as a form', async () => {
    const fetchImpl = vi.fn((_url: string, _init?: RequestInit) => answer({ ok: true }));
    await submitSearch(
      { keyword: 'Data Analyst', location: 'Remote' },
      new Blob(['resume text'], { type: 'text/plain' }),
      'resume.txt',
      fetchImpl,
    );
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toMatch(/\/trigger$/);
    expect(init?.method).toBe('POST');
    const form = init?.body as FormData;
    expect(form.get('keyword')).toBe('Data Analyst');
    expect(form.get('location')).toBe('Remote');
    expect((form.get('resume') as File).name).toBe('resume.txt');
  });

  it('passes on the error the backend gave for a failed search', async () => {
    await expect(
      submitSearch({ keyword: 'a', location: 'b' }, new Blob(['x']), 'r.pdf', () =>
        answer({ error: 'Resume seems empty or could not be read.' }, 400),
      ),
    ).rejects.toThrow('Resume seems empty');
  });

  it('starts the interviewer with the job title, description and room', async () => {
    const fetchImpl = vi.fn((_url: string, _init?: RequestInit) => answer({ status: 'started' }));
    const started = await startInterviewAgents('Analyst', 'SQL work', 'interview-abc', fetchImpl);
    expect(started).toBe(true);
    const [url, init] = fetchImpl.mock.calls[0];
    expect(url).toMatch(/\/run_agents$/);
    expect(JSON.parse(String(init?.body))).toEqual({
      job_title: 'Analyst',
      job_description: 'SQL work',
      room_name: 'interview-abc',
    });
  });

  it('says when mock mode only pretended to start the interviewer', async () => {
    const fetchImpl = vi.fn(() => answer({ status: 'started', mock: true }));
    expect(await startInterviewAgents('Analyst', '', 'interview-abc', fetchImpl)).toBe(false);
  });
});

describe('searchOutcome', () => {
  const scores = [{ jobId: 'ashby-ramp-1', resumeScore: 74 }];

  it('reads the Groq scores of a live search', () => {
    const body = { results: [{ data: { source: 'job_boards' } }, { data: { scores } }] };
    expect(searchOutcome(body)).toEqual({ mock: false, scores });
  });

  it('leaves out the sample scores of mock mode', () => {
    const body = { results: [{ data: { mock: true } }, { data: { mock: true, scores } }] };
    expect(searchOutcome(body)).toEqual({ mock: true, scores: [] });
  });

  it('copes with an answer of another shape', () => {
    for (const body of [null, 'ok', { results: [null, { data: null }] }]) {
      expect(searchOutcome(body)).toEqual({ mock: false, scores: [] });
    }
  });
});

describe('saved preferences', () => {
  it('prefers the address bar, then storage, then the defaults', () => {
    const storage = { getItem: (key: string) => (key === 'cp_role' ? 'Designer' : null) };
    expect(loadPrefs(storage, new URLSearchParams('location=Austin'))).toEqual({
      keyword: 'Designer',
      location: 'Austin',
    });
    expect(loadPrefs(undefined, undefined)).toEqual({
      keyword: 'Software Engineer',
      location: 'San Jose, CA',
    });
  });

  it('survives storage that throws', () => {
    const blocked = {
      getItem: () => {
        throw new Error('blocked');
      },
      setItem: () => {
        throw new Error('blocked');
      },
    };
    expect(loadPrefs(blocked).keyword).toBe('Software Engineer');
    expect(() => savePrefs({ keyword: 'a', location: 'b' }, blocked)).not.toThrow();
  });

  it('links to the dashboard with the search in the address', () => {
    expect(dashboardHref({ keyword: 'Data Analyst', location: 'San Jose, CA' })).toBe(
      '/dashboard?keyword=Data+Analyst&location=San+Jose%2C+CA',
    );
  });
});
