import { describe, expect, it } from "vitest";

import { applyAnswer, initialProgress, markHints, nextOpen, score, topics } from "./exerciseRun";
import type { ExerciseAnswerResult, ExerciseSummary } from "./types";

function result(patch: Partial<ExerciseAnswerResult>): ExerciseAnswerResult {
  return {
    gap_index: 0,
    correct: false,
    status: "retry",
    tries_used: 1,
    tries_left: 2,
    answer: null,
    finished: false,
    score: 0,
    total: 3,
    ...patch,
  };
}

function summary(id: string, topic: string, runs = 0): ExerciseSummary {
  return { id, topic, title: id, gap_count: 1, runs, best_score: null, last_score: null, last_finished_at: null };
}

describe("exerciseRun", () => {
  it("keeps a retried gap open with fewer tries", () => {
    const progress = applyAnswer(initialProgress(3, 3), result({}), "zielona herbate");
    expect(progress[0]).toEqual({ status: "open", triesLeft: 2, answer: null, lastWrong: "zielona herbate" });
    expect(progress[1]).toEqual({ status: "open", triesLeft: 3, answer: null, lastWrong: null });
  });

  it("settles a gap as correct or failed, with the answer", () => {
    let progress = applyAnswer(
      initialProgress(2, 3),
      result({ correct: true, status: "correct", tries_left: 0, answer: "Mecz" }),
      "mecz",
    );
    expect(progress[0]).toEqual({ status: "correct", triesLeft: 0, answer: "Mecz", lastWrong: null });
    progress = applyAnswer(progress, result({ gap_index: 1, status: "failed", tries_left: 0, answer: "Olę" }), "Ola");
    expect(progress[1]).toEqual({ status: "failed", triesLeft: 0, answer: "Olę", lastWrong: "Ola" });
    expect(score(progress)).toBe(1);
    expect(nextOpen(progress, 0)).toBeNull();
  });

  it("finds the next open gap, wrapping around", () => {
    const progress = applyAnswer(
      initialProgress(3, 3),
      result({ gap_index: 1, correct: true, status: "correct", tries_left: 0 }),
      "x",
    );
    expect(nextOpen(progress, 0)).toBe(2);
    expect(nextOpen(progress, 2)).toBe(0);
  });

  it("collects exercises into topics, counting the finished ones", () => {
    const list = topics([summary("a", "Biernik", 2), summary("b", "Biernik"), summary("c", "Wołacz")]);
    expect(list.map((t) => [t.title, t.exercises.map((e) => e.id), t.done])).toEqual([
      ["Biernik", ["a", "b"], 1],
      ["Wołacz", ["c"], 0],
    ]);
  });

  it("marks base forms in brackets", () => {
    expect(markHints(" (nasz szef), że odchodzisz?")).toEqual([
      [" ", false],
      ["(nasz szef)", true],
      [", że odchodzisz?", false],
    ]);
    expect(markHints("")).toEqual([]);
  });
});
