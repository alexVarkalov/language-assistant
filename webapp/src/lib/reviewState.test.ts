import { describe, expect, it } from "vitest";

import * as rs from "./reviewState";
import type { QueueCard } from "./types";

function card(id: number): QueueCard {
  return {
    id,
    direction: "target",
    prompt_text: `p${id}`,
    prompt_lang: "PL",
    answer_text: `a${id}`,
    answer_lang: "RU",
    repetition: 0,
    interval_days: 0,
    next_review_at: "2026-09-13T08:00:00Z",
  };
}

describe("reviewState", () => {
  it("starts in prompt phase with the first card", () => {
    const state = rs.load([card(1), card(2)], 5);
    expect(state.phase).toBe("prompt");
    expect(rs.current(state)?.id).toBe(1);
    expect(rs.progress(state)).toEqual({ done: 0, total: 5 });
    expect(rs.hasMoreOnServer(state)).toBe(true);
  });

  it("is done immediately when the queue is empty", () => {
    const state = rs.load([], 0);
    expect(state.phase).toBe("done");
    expect(rs.current(state)).toBeNull();
  });

  it("reveal only works from prompt", () => {
    const state = rs.load([card(1)], 1);
    const revealed = rs.reveal(state);
    expect(revealed.phase).toBe("answer");
    expect(rs.reveal(revealed)).toBe(revealed);
  });

  it("grading advances and finishes on the last card", () => {
    let state = rs.load([card(1), card(2)], 2);
    state = rs.startGrading(rs.reveal(state));
    expect(state.phase).toBe("grading");
    state = rs.gradeSucceeded(state, "2026-09-20T08:00:00Z");
    expect(state.phase).toBe("prompt");
    expect(rs.current(state)?.id).toBe(2);
    expect(state.graded).toBe(1);

    state = rs.gradeSucceeded(rs.startGrading(rs.reveal(state)), "2026-09-21T08:00:00Z");
    expect(state.phase).toBe("done");
    expect(state.graded).toBe(2);
    expect(state.lastNextReviewAt).toBe("2026-09-21T08:00:00Z");
    expect(rs.remaining(state)).toBe(0);
  });

  it("a failed grade returns to the answer side with an error", () => {
    let state = rs.startGrading(rs.reveal(rs.load([card(1)], 1)));
    state = rs.gradeFailed(state, "boom");
    expect(state.phase).toBe("answer");
    expect(state.error).toBe("boom");
    expect(state.graded).toBe(0);
  });

  it("skipping a vanished card does not count as graded", () => {
    let state = rs.startGrading(rs.reveal(rs.load([card(1), card(2)], 2)));
    state = rs.skipCurrent(state);
    expect(rs.current(state)?.id).toBe(2);
    expect(state.graded).toBe(0);
  });

  it("startGrading is a no-op outside the answer phase", () => {
    const state = rs.load([card(1)], 1);
    expect(rs.startGrading(state)).toBe(state);
  });

  it("marking known works from either side and counts as done", () => {
    const fromPrompt = rs.startMarkingKnown(rs.load([card(1), card(2)], 2));
    expect(fromPrompt.phase).toBe("grading");
    const marked = rs.knownSucceeded(fromPrompt);
    expect(rs.current(marked)?.id).toBe(2);
    expect(marked.graded).toBe(1);
    expect(marked.undoable?.id).toBe(1);

    const fromAnswer = rs.startMarkingKnown(rs.reveal(rs.load([card(1)], 1)));
    expect(fromAnswer.phase).toBe("grading");
  });

  it("undo brings the known card back on its front side", () => {
    const marked = rs.knownSucceeded(rs.startMarkingKnown(rs.reveal(rs.load([card(1), card(2)], 2))));
    const undone = rs.undoKnown(marked);
    expect(rs.current(undone)?.id).toBe(1);
    expect(undone.phase).toBe("prompt");
    expect(undone.graded).toBe(0);
    expect(undone.undoable).toBeNull();
    expect(rs.undoKnown(undone)).toBe(undone);
  });

  it("is not finished while the last card can still be undone", () => {
    const marked = rs.knownSucceeded(rs.startMarkingKnown(rs.load([card(1)], 1)));
    expect(marked.phase).toBe("done");
    expect(rs.finished(marked)).toBe(false);
    expect(rs.current(rs.undoKnown(marked))?.id).toBe(1);
    expect(rs.finished(rs.clearUndo(marked))).toBe(true);
  });

  it("grading the next card ends the undo offer", () => {
    const marked = rs.knownSucceeded(rs.startMarkingKnown(rs.load([card(1), card(2)], 2)));
    const grading = rs.startGrading(rs.reveal(marked));
    expect(grading.undoable).toBeNull();
  });

  it("a failed mark returns to the side the user was on", () => {
    const state = rs.load([card(1)], 1);
    const failed = rs.knownFailed(rs.startMarkingKnown(state), "prompt", "boom");
    expect(failed.phase).toBe("prompt");
    expect(failed.error).toBe("boom");
    expect(rs.startMarkingKnown(rs.load([], 0)).phase).toBe("done");
  });
});
