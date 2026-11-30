import type { Api } from "./api";

export interface Playable {
  play(): Promise<void>;
}

export interface SpeakerDeps {
  toUrl: (blob: Blob) => string;
  revoke: (url: string) => void;
  makeAudio: (url: string) => Playable;
}

const browserDeps: SpeakerDeps = {
  toUrl: (blob) => URL.createObjectURL(blob),
  revoke: (url) => URL.revokeObjectURL(url),
  makeAudio: (url) => new Audio(url),
};

/**
 * Plays a card's pronunciation. Each card's clip is downloaded once per session and replayed from memory;
 * concurrent taps on the same card share one download. `dispose()` frees the clips.
 */
export function createSpeaker(api: Pick<Api, "audio">, deps: SpeakerDeps = browserDeps) {
  const urls = new Map<number, Promise<string>>();

  function urlFor(cardId: number): Promise<string> {
    let url = urls.get(cardId);
    if (url === undefined) {
      url = api.audio(cardId).then(deps.toUrl);
      // A failed download is forgotten, so the next tap tries again.
      url.catch(() => urls.delete(cardId));
      urls.set(cardId, url);
    }
    return url;
  }

  return {
    async play(cardId: number): Promise<void> {
      await deps.makeAudio(await urlFor(cardId)).play();
    },
    dispose(): void {
      for (const url of urls.values()) url.then(deps.revoke, () => undefined);
      urls.clear();
    },
  };
}

export type Speaker = ReturnType<typeof createSpeaker>;
