'use client';

import React from 'react';
import { useRemoteParticipants, useTracks } from '@livekit/components-react';
import { Track } from 'livekit-client';
import type { TalkingHead } from '@met4citizen/talkinghead';
import { AVATAR_URL, audioLevel, findInterviewerAudio, nextMouthOpen } from './avatarLipSync';

type Status = 'loading' | 'ready' | 'error';

/**
 * A 3D interviewer face drawn with the open source TalkingHead library. When
 * `audio` is given, the mouth follows the loudness of that track, so it moves
 * in time with the interviewer's voice. Without it the face idles, blinks and
 * looks around.
 */
export function InterviewerAvatar(props: { audio?: MediaStreamTrack; caption?: string }) {
  const container = React.useRef<HTMLDivElement>(null);
  const [head, setHead] = React.useState<TalkingHead>();
  const [status, setStatus] = React.useState<Status>('loading');
  const [progress, setProgress] = React.useState(0);

  React.useEffect(() => {
    const node = container.current;
    if (!node) {
      return;
    }
    let cancelled = false;
    let instance: TalkingHead | undefined;
    (async () => {
      try {
        // three.js and TalkingHead only run in the browser, so load them here.
        const { TalkingHead } = await import('@met4citizen/talkinghead');
        if (cancelled) return;
        instance = new TalkingHead(node, {
          // Lip sync comes from the voice itself, so no text lip sync modules.
          lipsyncModules: [],
          lipsyncLang: 'en',
          cameraView: 'head',
          cameraRotateEnable: false,
          cameraZoomEnable: false,
          cameraPanEnable: false,
          modelFPS: 30,
        });
        await instance.showAvatar(
          { url: AVATAR_URL, body: 'F', avatarMood: 'neutral', lipsyncLang: 'en' },
          (event) => {
            if (event.lengthComputable) {
              setProgress(Math.round((100 * event.loaded) / event.total));
            }
          },
        );
        if (cancelled) return;
        setHead(instance);
        setStatus('ready');
      } catch (error) {
        console.error('Could not load the interviewer avatar', error);
        if (!cancelled) setStatus('error');
      }
    })();
    return () => {
      cancelled = true;
      instance?.stop();
      instance?.dispose();
    };
  }, []);

  React.useEffect(() => {
    if (!head || !props.audio) {
      return;
    }
    const context = new AudioContext();
    const source = context.createMediaStreamSource(new MediaStream([props.audio]));
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    source.connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    let mouth = 0;
    let frame = 0;
    const tick = () => {
      analyser.getFloatTimeDomainData(samples);
      mouth = nextMouthOpen(mouth, audioLevel(samples));
      head.setValue('jawOpen', mouth * 0.5);
      head.setValue('viseme_aa', mouth);
      frame = requestAnimationFrame(tick);
    };
    // Browsers start audio contexts suspended until the page has had a click,
    // and joining the room is that click.
    context.resume().catch(() => undefined);
    frame = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(frame);
      head.setValue('jawOpen', 0);
      head.setValue('viseme_aa', 0);
      source.disconnect();
      context.close().catch(() => undefined);
    };
  }, [head, props.audio]);

  return (
    <figure className="interviewer-avatar" data-status={status}>
      <div ref={container} className="interviewer-avatar__stage" aria-hidden="true" />
      <figcaption>
        {status === 'loading' && `Loading the interviewer (${progress}%)`}
        {status === 'error' && 'The interviewer avatar could not load, but the interview still works.'}
        {status === 'ready' && (props.caption ?? 'Your interviewer')}
      </figcaption>
    </figure>
  );
}

/** The avatar inside a joined room, lip synced to the interview agent's voice. */
export function RoomInterviewerAvatar() {
  const participants = useRemoteParticipants();
  // Re-render when any microphone track is subscribed or unsubscribed.
  useTracks([Track.Source.Microphone]);
  const audio = findInterviewerAudio(participants);
  return (
    <InterviewerAvatar
      audio={audio}
      caption={audio ? 'Your interviewer' : 'Waiting for the interviewer to join'}
    />
  );
}
