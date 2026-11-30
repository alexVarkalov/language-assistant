import type { QueueCard } from "./types";

export type Phase = "prompt" | "answer" | "grading" | "done";

export interface ReviewState {
  cards: QueueCard[];
  index: number;
  phase: Phase;
  graded: number;
  totalDue: number;
  lastNextReviewAt: string | null;
  error: string | null;
  // The card just marked "I know it", while its undo is still offered. It stays at cards[index - 1].
  undoable: QueueCard | null;
}

export function load(cards: QueueCard[], totalDue: number): ReviewState {
  return {
    cards,
    index: 0,
    phase: cards.length === 0 ? "done" : "prompt",
    graded: 0,
    totalDue,
    lastNextReviewAt: null,
    error: null,
    undoable: null,
  };
}

export function current(state: ReviewState): QueueCard | null {
  return state.phase === "done" ? null : (state.cards[state.index] ?? null);
}

export function reveal(state: ReviewState): ReviewState {
  if (state.phase !== "prompt") return state;
  return { ...state, phase: "answer" };
}

export function startGrading(state: ReviewState): ReviewState {
  if (state.phase !== "answer") return state;
  return { ...state, phase: "grading", error: null, undoable: null };
}

// "I know it" works on either side of the card: the user may know the word before revealing it.
export function startMarkingKnown(state: ReviewState): ReviewState {
  if (state.phase !== "prompt" && state.phase !== "answer") return state;
  return { ...state, phase: "grading", error: null, undoable: null };
}

export function knownSucceeded(state: ReviewState): ReviewState {
  const card = state.cards[state.index] ?? null;
  return advance({ ...state, graded: state.graded + 1, undoable: card });
}

export function knownFailed(state: ReviewState, previous: "prompt" | "answer", message: string): ReviewState {
  return { ...state, phase: previous, error: message };
}

// Brings the card marked known back as the current one, on its front side.
export function undoKnown(state: ReviewState): ReviewState {
  if (state.undoable === null || state.index === 0) return state;
  return { ...state, index: state.index - 1, phase: "prompt", graded: state.graded - 1, undoable: null, error: null };
}

export function clearUndo(state: ReviewState): ReviewState {
  return state.undoable === null ? state : { ...state, undoable: null };
}

// The session is over once the queue ran out and nothing can be undone any more.
export function finished(state: ReviewState): boolean {
  return state.phase === "done" && state.undoable === null;
}

export function gradeSucceeded(state: ReviewState, nextReviewAt: string): ReviewState {
  return advance({ ...state, graded: state.graded + 1, lastNextReviewAt: nextReviewAt });
}

export function gradeFailed(state: ReviewState, message: string): ReviewState {
  return { ...state, phase: "answer", error: message };
}

// Used when the server says the card no longer exists (deleted meanwhile): drop it silently.
export function skipCurrent(state: ReviewState): ReviewState {
  return advance(state);
}

export function remaining(state: ReviewState): number {
  return state.phase === "done" ? 0 : state.cards.length - state.index;
}

export function progress(state: ReviewState): { done: number; total: number } {
  return { done: state.graded, total: Math.max(state.totalDue, state.cards.length) };
}

export function hasMoreOnServer(state: ReviewState): boolean {
  return state.totalDue > state.cards.length;
}

function advance(state: ReviewState): ReviewState {
  const nextIndex = state.index + 1;
  if (nextIndex >= state.cards.length) {
    return { ...state, index: nextIndex, phase: "done", error: null };
  }
  return { ...state, index: nextIndex, phase: "prompt", error: null };
}
