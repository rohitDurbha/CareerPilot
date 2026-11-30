// The TalkingHead package ships plain JavaScript, so these are the few parts
// the interview room uses.
declare module '@met4citizen/talkinghead' {
  export class TalkingHead {
    constructor(node: HTMLElement, options?: Record<string, unknown>);
    showAvatar(
      avatar: Record<string, unknown>,
      onprogress?: ((event: ProgressEvent) => void) | null,
    ): Promise<void>;
    setValue(morphTarget: string, value: number, ms?: number | null): void;
    start(): void;
    stop(): void;
    dispose(): void;
  }
}
