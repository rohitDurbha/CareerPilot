'use client';

import * as React from 'react';

/**
 * The browser's own voice and speech recognition, for the practice interview.
 * Both are optional. Firefox has no recognition, so the page hides the button
 * and typing always works.
 */

interface RecognitionResult {
  isFinal: boolean;
  0: { transcript: string };
}

export interface Recognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult:
    | ((event: { resultIndex: number; results: ArrayLike<RecognitionResult> }) => void)
    | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}

type RecognitionClass = new () => Recognition;

function recognitionClass(): RecognitionClass | undefined {
  const scope = window as unknown as Record<string, RecognitionClass | undefined>;
  return scope.SpeechRecognition || scope.webkitSpeechRecognition;
}

/** The finished phrases of one recognition event, joined into one piece of text. */
export function finalText(event: {
  resultIndex: number;
  results: ArrayLike<RecognitionResult>;
}): string {
  const parts: string[] = [];
  for (let i = event.resultIndex; i < event.results.length; i += 1) {
    if (event.results[i].isFinal) parts.push(event.results[i][0].transcript.trim());
  }
  return parts.filter(Boolean).join(' ');
}

/** What to tell the visitor about a recognition error, or '' when it is harmless. */
export function dictationProblem(code: string): string {
  if (code === 'aborted' || code === 'no-speech') return '';
  if (code === 'not-allowed' || code === 'service-not-allowed') {
    return 'The microphone is blocked for this site. Allow it in your browser, or type your answer.';
  }
  if (code === 'audio-capture') return 'No microphone was found. You can type your answer instead.';
  return 'Your browser could not turn speech into text just now. You can type your answer instead.';
}

export function useDictation(onText: (text: string) => void) {
  const [supported, setSupported] = React.useState(false);
  const [listening, setListening] = React.useState(false);
  const [error, setError] = React.useState('');
  const active = React.useRef<Recognition | null>(null);

  React.useEffect(() => {
    setSupported(Boolean(recognitionClass()));
    return () => active.current?.abort();
  }, []);

  const start = () => {
    const Recogniser = recognitionClass();
    if (!Recogniser || active.current) return;
    setError('');
    const session = new Recogniser();
    session.continuous = true;
    session.interimResults = false;
    session.lang = 'en-US';
    // onText belongs to the question that was on screen when speaking began, so
    // words that arrive late still go to that question.
    session.onresult = (event) => {
      const text = finalText(event);
      if (text) onText(text);
    };
    session.onerror = (event) => setError(dictationProblem(event.error));
    session.onend = () => {
      if (active.current === session) active.current = null;
      setListening(false);
    };
    active.current = session;
    try {
      session.start();
      setListening(true);
    } catch {
      active.current = null;
      setError(dictationProblem('failed'));
    }
  };

  const stop = () => active.current?.stop();

  return { supported, listening, error, start, stop };
}

export function useReadAloud() {
  const [supported, setSupported] = React.useState(false);
  const [speaking, setSpeaking] = React.useState(false);

  React.useEffect(() => {
    if (!('speechSynthesis' in window)) return;
    setSupported(true);
    return () => window.speechSynthesis.cancel();
  }, []);

  const stop = () => {
    if (supported) window.speechSynthesis.cancel();
    setSpeaking(false);
  };

  const speak = (text: string) => {
    window.speechSynthesis.cancel();
    const line = new SpeechSynthesisUtterance(text);
    line.lang = 'en-US';
    line.onend = () => setSpeaking(false);
    line.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(line);
  };

  return { supported, speaking, speak, stop };
}
