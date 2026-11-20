/**
 * The student's test state, kept in localStorage so a refresh or a dropped
 * connection loses nothing. One entry per paper on this device.
 */
import type { ResponseInput } from "./api";

export interface QuestionState {
  answer: string | null;
  time_ms: number;
  answer_changes: number;
}

export interface TestState {
  attemptId: string;
  nickname: string;
  current: number; // 0-based index of the question on screen
  responses: Record<string, QuestionState>;
  /** JSON of each question's state as last accepted by the server; differs => needs sync. */
  synced: Record<string, string>;
  submitted: boolean;
}

const key = (paperId: string) => `telescore:test:${paperId}`;

export function loadTestState(paperId: string): TestState | null {
  try {
    const raw = localStorage.getItem(key(paperId));
    return raw ? (JSON.parse(raw) as TestState) : null;
  } catch {
    return null;
  }
}

export function saveTestState(paperId: string, state: TestState): void {
  try {
    localStorage.setItem(key(paperId), JSON.stringify(state));
  } catch {
    /* storage full or blocked: the server copy still has everything synced so far */
  }
}

/** Forget this device's attempt on a paper (the demo uses it to let another student take the same test). */
export function clearTestState(paperId: string): void {
  try {
    localStorage.removeItem(key(paperId));
  } catch {
    /* blocked storage: nothing to clear */
  }
}

export const emptyQuestion = (): QuestionState => ({ answer: null, time_ms: 0, answer_changes: 0 });

/**
 * Apply a new answer. The first answer is not a change; replacing or clearing an
 * existing answer is. Choosing the same answer again does nothing.
 */
export function withAnswer(q: QuestionState, answer: string | null): QuestionState {
  if (q.answer === answer) return q;
  return { ...q, answer, answer_changes: q.answer_changes + (q.answer === null ? 0 : 1) };
}

/** Questions whose state differs from what the server last accepted. */
export function pendingResponses(state: TestState): ResponseInput[] {
  return Object.entries(state.responses)
    .filter(([qid, q]) => state.synced[qid] !== JSON.stringify(q))
    .map(([question_id, q]) => ({ question_id, ...q }));
}

/** Matches the server's check: a finite number. */
export function isNumericAnswer(value: string): boolean {
  const v = value.trim();
  return v !== "" && /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(v) && Number.isFinite(Number(v));
}

export function formatClock(ms: number): string {
  const s = Math.floor(ms / 1000);
  const m = Math.floor(s / 60);
  const h = Math.floor(m / 60);
  const pad = (n: number) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m % 60)}:${pad(s % 60)}` : `${pad(m)}:${pad(s % 60)}`;
}
