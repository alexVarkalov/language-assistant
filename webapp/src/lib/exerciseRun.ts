import type { ExerciseAnswerResult, ExerciseSummary } from "./types";

// One gap of a test in progress, as the Tests screen shows it. The server counts the tries and judges the
// answers; this only mirrors its replies.
export interface GapProgress {
  status: "open" | "correct" | "failed";
  triesLeft: number;
  answer: string | null; // the expected answer, once settled
  lastWrong: string | null; // the last wrong answer typed
}

export function initialProgress(count: number, maxTries: number): GapProgress[] {
  return Array.from({ length: count }, () => ({ status: "open", triesLeft: maxTries, answer: null, lastWrong: null }));
}

export function applyAnswer(progress: GapProgress[], result: ExerciseAnswerResult, given: string): GapProgress[] {
  return progress.map((gap, index) => {
    if (index !== result.gap_index) return gap;
    return {
      status: result.status === "retry" ? "open" : result.status,
      triesLeft: result.tries_left,
      answer: result.answer,
      lastWrong: result.correct ? null : given,
    };
  });
}

// The next gap still to answer after `from`, wrapping around; null when every gap is settled.
export function nextOpen(progress: GapProgress[], from: number): number | null {
  for (let step = 1; step <= progress.length; step++) {
    const index = (from + step) % progress.length;
    if (progress[index]?.status === "open") return index;
  }
  return null;
}

export function score(progress: GapProgress[]): number {
  return progress.filter((gap) => gap.status === "correct").length;
}

export interface Topic {
  title: string;
  exercises: ExerciseSummary[];
  done: number; // exercises the user has finished at least once
}

// The topics in the order the server sorts them (by topic, then exercise id), each with its exercises.
export function topics(exercises: ExerciseSummary[]): Topic[] {
  const byTitle = new Map<string, Topic>();
  for (const exercise of exercises) {
    let topic = byTitle.get(exercise.topic);
    if (topic === undefined) {
      topic = { title: exercise.topic, exercises: [], done: 0 };
      byTitle.set(exercise.topic, topic);
    }
    topic.exercises.push(exercise);
    if (exercise.runs > 0) topic.done += 1;
  }
  return [...byTitle.values()];
}

// Text with the base forms in brackets marked, so they can be set in italics: "Pożyczyłam (twoja siostra)."
// → [["Pożyczyłam ", false], ["(twoja siostra)", true], [".", false]].
export function markHints(text: string): [string, boolean][] {
  return text
    .split(/(\([^()]*\))/)
    .filter((piece) => piece !== "")
    .map((piece) => [piece, piece.startsWith("(") && piece.endsWith(")")]);
}
