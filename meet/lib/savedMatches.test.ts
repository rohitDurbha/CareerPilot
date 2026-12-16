import { describe, expect, it } from 'vitest';
import { clearMatches, loadMatches, saveMatches, withScores } from './savedMatches';

function memoryStorage() {
  const items = new Map<string, string>();
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    removeItem: (key: string) => void items.delete(key),
  };
}

const prefs = { keyword: 'Data Analyst', location: 'Remote' };

describe('saved matches', () => {
  it('gives back the openings of the last search until they are cleared', () => {
    const storage = memoryStorage();
    expect(loadMatches(storage)).toBeNull();
    expect(saveMatches(prefs, [{ jobId: 'a', skillMatch: 80 }], storage, 1000)).toBe(true);
    expect(loadMatches(storage)).toEqual({
      prefs,
      jobs: [{ jobId: 'a', skillMatch: 80 }],
      savedAt: 1000,
    });
    clearMatches(storage);
    expect(loadMatches(storage)).toBeNull();
  });

  it('replaces older matches when a new search finds nothing', () => {
    const storage = memoryStorage();
    saveMatches(prefs, [{ jobId: 'a' }], storage);
    saveMatches(prefs, [], storage);
    expect(loadMatches(storage)?.jobs).toEqual([]);
  });

  it('reports a browser that refuses to store, and never throws', () => {
    const refuse = () => {
      throw new Error('blocked');
    };
    const blocked = { getItem: refuse, setItem: refuse, removeItem: refuse };
    expect(saveMatches(prefs, [], blocked)).toBe(false);
    expect(saveMatches(prefs, [])).toBe(false);
    expect(loadMatches(blocked)).toBeNull();
    expect(() => clearMatches(blocked)).not.toThrow();
  });

  it('ignores stored text it cannot use', () => {
    for (const text of ['not json', '[]', '{"jobs":[]}', '{"jobs":[],"savedAt":1,"prefs":{}}']) {
      expect(loadMatches({ getItem: () => text })).toBeNull();
    }
  });
});

describe('withScores', () => {
  it('adds each score to its own opening and leaves the rest alone', () => {
    const jobs = [
      { jobId: 'a', skillMatch: 80, matchedSkills: ['SQL'] },
      { jobId: 'b', skillMatch: 60 },
    ];
    const merged = withScores(jobs, [
      { jobId: 'a', resumeScore: 72, matchedSkills: ['SQL', 'dbt'] },
    ]);
    expect(merged[0]).toEqual({
      jobId: 'a',
      skillMatch: 80,
      resumeScore: 72,
      matchedSkills: ['SQL', 'dbt'],
    });
    expect(merged[1]).toEqual(jobs[1]);
  });
});
