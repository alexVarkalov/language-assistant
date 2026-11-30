import { describe, expect, it, vi } from "vitest";

import { createSpeaker, type SpeakerDeps } from "./speaker";

function setup(audio: (cardId: number) => Promise<Blob>) {
  const played: string[] = [];
  const revoked: string[] = [];
  let n = 0;
  const deps: SpeakerDeps = {
    toUrl: () => `blob:${++n}`,
    revoke: (url) => revoked.push(url),
    makeAudio: (url) => ({ play: async () => void played.push(url) }),
  };
  const api = { audio: vi.fn(audio) };
  return { speaker: createSpeaker(api, deps), api, played, revoked };
}

describe("createSpeaker", () => {
  it("downloads a clip once and replays it", async () => {
    const { speaker, api, played } = setup(async () => new Blob(["mp3"]));

    await speaker.play(7);
    await speaker.play(7);
    await speaker.play(8);

    expect(api.audio.mock.calls.map(([id]) => id)).toEqual([7, 8]);
    expect(played).toEqual(["blob:1", "blob:1", "blob:2"]);
  });

  it("shares one download between overlapping taps", async () => {
    const { speaker, api } = setup(async () => new Blob(["mp3"]));

    await Promise.all([speaker.play(7), speaker.play(7)]);

    expect(api.audio).toHaveBeenCalledTimes(1);
  });

  it("retries after a failed download", async () => {
    let fail = true;
    const { speaker, api, played } = setup(async () => {
      if (fail) throw new Error("503");
      return new Blob(["mp3"]);
    });

    await expect(speaker.play(7)).rejects.toThrow("503");
    fail = false;
    await speaker.play(7);

    expect(api.audio).toHaveBeenCalledTimes(2);
    expect(played).toEqual(["blob:1"]);
  });

  it("frees the clips on dispose", async () => {
    const { speaker, revoked } = setup(async () => new Blob(["mp3"]));
    await speaker.play(7);

    speaker.dispose();
    await Promise.resolve();

    expect(revoked).toEqual(["blob:1"]);
  });
});
