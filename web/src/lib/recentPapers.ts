/** Papers this teacher made on this device, so their results can be reopened. Newest first. */
import type { PaperCreated } from "./api";

export interface RecentPaper {
  paper_id: string;
  questions: number;
  created_at: string;
}

const KEY = "telescore:recent-papers";
const MAX = 8;

export function loadRecentPapers(): RecentPaper[] {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "[]") as RecentPaper[];
  } catch {
    return [];
  }
}

/** Add a new paper to the front of the list and return the updated list. */
export function rememberPaper(made: PaperCreated): RecentPaper[] {
  const entry = { paper_id: made.paper.paper_id, questions: made.paper.question_ids.length, created_at: made.paper.created_at };
  const list = [entry, ...loadRecentPapers().filter((p) => p.paper_id !== entry.paper_id)].slice(0, MAX);
  try {
    localStorage.setItem(KEY, JSON.stringify(list));
  } catch {
    /* storage blocked: the list just won't persist */
  }
  return list;
}
