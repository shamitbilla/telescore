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

// --------------------------------------------------------------------------- reports
// Mirror engine/analyzer.py (StudentMetrics, ClassMetrics) and api/routes.py.

export type Lang = "en" | "mr";
export type Outcome = "correct" | "wrong" | "skipped";
/** Who wrote the text shown: code ("rules") or Gemini's checked rewrite (English only). */
export type ReportPath = "rules" | "gemini" | "gemini_retry";
/** Progress of the background Gemini rewrite of the English report. */
export type UpgradeStatus = "pending" | "done" | "failed";

export interface ReportContent {
  headline: string;
  actions: string[];
}

export interface QuestionResult {
  position: number;
  question_id: string;
  unit_id: string;
  chapter: string;
  topic: string;
  type: QuestionType;
  answer: string | null;
  correct_answer: string;
  outcome: Outcome;
  marks: number;
  marks_lost: number;
  time_s: number;
  answer_changes: number;
  rapid_guess: boolean;
  rapid_threshold_s: number;
}

export interface ChapterResult {
  unit_id: string;
  chapter: string;
  questions: number;
  correct: number;
  wrong: number;
  skipped: number;
  marks: number;
  marks_lost: number;
  accuracy_percent: number;
}

export interface StudentMetrics {
  attempt_id: string;
  paper_id: string;
  questions: number;
  answered: number;
  correct: number;
  wrong: number;
  skipped: number;
  score: number;
  max_score: number;
  accuracy_percent: number;
  marks_lost: number;
  total_time_s: number;
  mean_time_s: number;
  answer_changes: number;
  questions_changed: number;
  chapters: ChapterResult[];
  fix_first: { unit_id: string; chapter: string; marks_lost: number; share_of_next_paper_percent: number }[];
  guessing: { rapid_guesses: number; rapid_guesses_wrong: number; flag_at: number; flagged: boolean; rule: string };
  rushing: {
    checked: boolean;
    flagged: boolean;
    last_questions: number;
    early_mean_time_s: number;
    last_mean_time_s: number;
    early_accuracy_percent: number;
    last_accuracy_percent: number;
  };
  predicted: { low: number; high: number; median: number; max_score: number } | null;
  question_results: QuestionResult[];
}

export interface ChapterCompare {
  unit_id: string;
  chapter: string;
  you_percent: number;
  class_percent: number;
}

/** Rank, class average and class results against the class so far (null while you are the only submission). */
export interface StudentInsights {
  class_size: number;
  rank: number;
  rank_text: string;
  average_text: string;
  style_text: string | null;
  chapters: ChapterCompare[];
  questions: { position: number; right_percent: number; text: string }[];
}

export interface ClassInsights {
  style_text: string | null;
  questions: { position: number; right_percent: number; common_wrong: string | null; shared_mistake: boolean; text: string | null }[];
  score_distribution: { low: number; high: number; students: number }[];
  not_submitted: number;
}

export interface StudentReport {
  attempt_id: string;
  language: Lang;
  path: ReportPath;
  upgrade: UpgradeStatus;
  metrics: StudentMetrics;
  report: ReportContent;
  insights: StudentInsights | null;
}

export interface ClassStudent {
  number: number;
  label: string;
  attempt_id: string;
  nickname: string;
  score: number;
  correct: number;
  wrong: number;
  skipped: number;
  accuracy_percent: number;
  rapid_guesses: number;
  rapid_guesses_wrong: number;
  marks_lost_fast_wrong: number;
  marks_lost_rushing: number;
  guessing_flagged: boolean;
  rushing_flagged: boolean;
}

export interface ClassChapter {
  unit_id: string;
  chapter: string;
  questions_in_paper: number;
  class_accuracy_percent: number;
  marks_lost_total: number;
  share_of_next_paper_percent: number;
  cells: { correct: number; questions: number; accuracy_percent: number | null }[];
}

export interface QuestionStat {
  position: number;
  question_id: string;
  chapter: string;
  topic: string;
  type: QuestionType;
  right: number;
  wrong: number;
  skipped: number;
  right_percent: number;
  common_wrong: string | null;
  common_wrong_count: number;
  shared_mistake: boolean;
}

export interface ClassMetrics {
  question_stats: QuestionStat[];
  paper_id: string;
  submissions: number;
  questions: number;
  max_score: number;
  mean_score: number;
  highest_score: number;
  lowest_score: number;
  class_accuracy_percent: number;
  marks_lost_guessing_total: number;
  marks_lost_rushing_total: number;
  hardest_question: {
    position: number;
    question_id: string;
    unit_id: string;
    chapter: string;
    topic: string;
    wrong: number;
    skipped: number;
    marks_lost_total: number;
  } | null;
  chapters: ClassChapter[];
  students: ClassStudent[];
  reteach: {
    unit_id: string;
    chapter: string;
    marks_lost_total: number;
    class_accuracy_percent: number;
    share_of_next_paper_percent: number;
  } | null;
  guessers: string[];
  rushers: string[];
}

export interface ClassReport {
  paper_id: string;
  language: Lang;
  path: ReportPath;
  upgrade: UpgradeStatus;
  submissions: number;
  report: ReportContent;
  metrics: ClassMetrics;
}

export interface PaperResults {
  paper_id: string;
  submissions: number;
  in_progress: number;
  students: { label: string; nickname: string; attempt_id: string; score: number }[];
  metrics: ClassMetrics;
  class_report: ClassReport | null;
  insights: ClassInsights;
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
  blueprintMap: () => request<BlueprintMap>("GET", "/api/blueprint/map"),
  /** `noDiagrams` leaves out questions with a diagram (the demo uses it: the bank's diagrams are watermarked). */
  makePaper: (unit_ids: string[], n: number, class_id?: string, noDiagrams = false) =>
    request<PaperCreated>("POST", "/api/papers", {
      unit_ids,
      n,
      ...(class_id ? { class_id } : {}),
      ...(noDiagrams ? { exclude_diagrams: true } : {}),
    }),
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
  studentReport: (attemptId: string, lang: Lang) =>
    request<StudentReport>("GET", `/api/attempts/${encodeURIComponent(attemptId)}/report?lang=${lang}`),
  results: (paperId: string) => request<PaperResults>("GET", `/api/papers/${encodeURIComponent(paperId)}/results`),
};

// --------------------------------------------------------------------------- blueprint page
// Mirrors engine/blueprint_map.py.

export interface MapTile {
  id: string;
  name: string;
  short_name: string;
  group: string;
  rect: { x: number; y: number; w: number; h: number };
  questions: number;
  label: string;
  order: number;
  sentences: string[];
}

export interface BlueprintMap {
  heading: string;
  area_height_ratio: number;
  groups: Record<string, string>;
  tiles: MapTile[];
  how_we_made_this: string[];
  footnote: string;
}
