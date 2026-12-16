import { describe, expect, it, vi } from 'vitest';
import { backendPath, createDemoFetch, isStaticDemo, type RecordedAnswers } from './staticDemo';
import { fetchLatestJobs, submitSearch } from './jobsClient';

const ANSWERS: RecordedAnswers = {
  'GET /latest_jobs': {
    status: 200,
    body: { count: 1, jobs: [{ jobId: 'mock-1', jobTitle: 'Data Analyst', resumeScore: 91 }] },
  },
  'POST /trigger': { status: 200, body: { results: [{ status: 200, data: { mock: true } }] } },
  'GET /': { status: 200, body: 'CareerPilot backend' },
};

describe('backendPath', () => {
  it('finds the backend path behind the demo address', () => {
    expect(backendPath('demo-api/latest_jobs?limit=5', 'demo-api')).toBe('/latest_jobs');
    expect(backendPath('demo-api', 'demo-api/')).toBe('/');
    expect(backendPath('demo-api/job_boards#top', 'demo-api')).toBe('/job_boards');
  });

  it('leaves other addresses alone', () => {
    expect(backendPath('demo-apix/latest_jobs', 'demo-api')).toBeNull();
    expect(backendPath('https://example.test/latest_jobs', 'demo-api')).toBeNull();
  });
});

describe('createDemoFetch', () => {
  it('answers backend calls from the recordings and passes other calls on', async () => {
    const realFetch = vi.fn(async () => new Response('network'));
    const demoFetch = createDemoFetch(ANSWERS, 'demo-api', realFetch);

    const jobs = await demoFetch('demo-api/latest_jobs');
    expect(jobs.status).toBe(200);
    expect(((await jobs.json()) as { count: number }).count).toBe(1);

    const text = await demoFetch('demo-api/');
    expect(text.headers.get('Content-Type')).toBe('text/plain');
    expect(await text.text()).toBe('CareerPilot backend');

    const missing = await demoFetch('demo-api/job_boards?keywords=x', { method: 'GET' });
    expect(missing.status).toBe(404);
    expect(await missing.json()).toEqual({
      error: 'The static demo has no answer for GET /job_boards',
    });

    expect(await (await demoFetch('/demo-api.json')).text()).toBe('network');
    expect(realFetch).toHaveBeenCalledTimes(1);
  });

  it('loads the recordings once, on the first backend call', async () => {
    const load = vi.fn(async () => ANSWERS);
    const realFetch = vi.fn(async () => new Response('network'));
    const demoFetch = createDemoFetch(load, 'demo-api', realFetch);
    expect(load).not.toHaveBeenCalled();

    await demoFetch('demo-api/latest_jobs');
    await demoFetch('demo-api/trigger', { method: 'post' });
    expect(load).toHaveBeenCalledTimes(1);
    expect(realFetch).not.toHaveBeenCalled();
  });

  it('drives the job client like the real backend', async () => {
    const demoFetch = createDemoFetch(ANSWERS, 'demo-api', vi.fn());
    const base = process.env.NEXT_PUBLIC_CAREERPILOT_API_URL;
    process.env.NEXT_PUBLIC_CAREERPILOT_API_URL = 'demo-api';
    try {
      const jobs = await fetchLatestJobs(demoFetch);
      expect(jobs.map((job) => job.jobTitle)).toEqual(['Data Analyst']);
      await expect(
        submitSearch(
          { keyword: 'Data', location: 'Remote' },
          new Blob(['%PDF']),
          'cv.pdf',
          demoFetch,
        ),
      ).resolves.toEqual({ mock: true, scores: [] });
    } finally {
      if (base === undefined) delete process.env.NEXT_PUBLIC_CAREERPILOT_API_URL;
      else process.env.NEXT_PUBLIC_CAREERPILOT_API_URL = base;
    }
  });
});

describe('isStaticDemo', () => {
  it('is on only when the build sets the flag to 1', () => {
    expect(isStaticDemo('1')).toBe(true);
    expect(isStaticDemo(undefined)).toBe(false);
    expect(isStaticDemo('true')).toBe(false);
  });
});
