import { expect, it } from 'vitest';
import { dictationProblem, finalText } from './speech';

const result = (transcript: string, isFinal = true) => ({ isFinal, 0: { transcript } });

it('joins only the finished phrases since the last event', () => {
  const results = [result('already kept'), result(' I built it '), result('maybe', false)];
  expect(finalText({ resultIndex: 1, results })).toBe('I built it');
  expect(finalText({ resultIndex: 2, results })).toBe('');
});

it('explains a blocked microphone and stays quiet about a pause', () => {
  expect(dictationProblem('not-allowed')).toContain('microphone is blocked');
  expect(dictationProblem('network')).toContain('type your answer');
  expect(dictationProblem('no-speech')).toBe('');
  expect(dictationProblem('aborted')).toBe('');
});
