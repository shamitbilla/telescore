/**
 * Typed client for the Telescore API. Same origin: the Cloud Run service serves
 * both this app and /api, so every call is a relative path.
 * Types mirror the Pydantic models in src/telescore (engine/blueprint_view.py,
 * engine/test_runner.py, api/routes.py).
 */

export type QuestionType = "MCQ" | "NUM";

export interface RepeatedPattern {
  pattern_id: string;
  name: string;
  papers_asked: number;
  papers_total: number;
  label: string;
}

export interface Topic {
  name: string;
  chance_percent: number;
  label: string;
  past_questions: number;
  repeated_patterns: RepeatedPattern[];
}

export interface Chapter {
  unit_id: string;
  name: string;
  questions: number;
  probably_none: boolean;
  chance_percent: number;
  label: string;
  style: { numerical_percent: number; calculation_percent: number; theory_percent: number };
  trend: { direction: "growing" | "steady" | "shrinking"; share_2024_percent: number; share_2025_percent: number };
  topics: Topic[];
}

export interface BlueprintView {
  blueprint_id: string;
  exam: string;
  subject: string;
  target: string;
  model_version: string;
  created_at: string;
  total_questions: number;
  history_papers: number;
  history_note: string;
  chapters: Chapter[];
}

export interface Paper {
  paper_id: string;
  class_id: string;
  blueprint_id: string;
  unit_ids: string[];
  question_ids: string[];
  seed: number;
  allocation: Record<string, number>;
  notes: string[];
  created_at: string;
}

export interface PaperCreated {
  paper: Paper;
  student_url: string;
  questions: { position: number; question_id: string; unit_id: string; type: QuestionType; pattern: string }[];
}

export interface StudentQuestion {
  position: number;
  question_id: string;
  type: QuestionType;
  text: string;
  options: string[];
  diagram_url: string | null;
}

export interface StudentPaper {
  paper_id: string;
  total_questions: number;
  marking: { type: QuestionType; correct: number; wrong: number }[];
  questions: StudentQuestion[];
}

export interface ResponseInput {
  question_id: string;
  answer: string | null;
  time_ms: number;
  answer_changes: number;
}

/** An API error with the HTTP status and the server's message. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown, keepalive = false): Promise<T> {
  const res = await fetch(path, {
    method,
    keepalive,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export const api = {
  blueprint: () => request<BlueprintView>("GET", "/api/blueprint"),
  makePaper: (unit_ids: string[], n: number, class_id?: string) =>
    request<PaperCreated>("POST", "/api/papers", class_id ? { unit_ids, n, class_id } : { unit_ids, n }),
  paper: (paperId: string) => request<StudentPaper>("GET", `/api/papers/${encodeURIComponent(paperId)}`),
  startAttempt: (paperId: string, nickname: string) =>
    request<{ attempt_id: string; paper_id: string; nickname: string }>(
      "POST",
      `/api/papers/${encodeURIComponent(paperId)}/attempts`,
      { nickname },
    ),
  saveResponses: (attemptId: string, responses: ResponseInput[]) =>
    request<{ attempt_id: string; saved: number }>("PUT", `/api/attempts/${encodeURIComponent(attemptId)}/responses`, {
      responses,
    }, true),
  submit: (attemptId: string) =>
    request<{ answered: number; total_questions: number }>("POST", `/api/attempts/${encodeURIComponent(attemptId)}/submit`),
};
