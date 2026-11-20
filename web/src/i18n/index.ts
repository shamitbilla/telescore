/**
 * Student report screen labels in English and Marathi.
 *
 * The strings live in studentReport.json so scripts/export_marathi_templates.py can put them
 * in docs/marathi_templates.md for proofreading. {name} parts are filled by fmt(); numbers
 * are always Western digits, the same in both languages.
 */
import labels from "./studentReport.json";
import type { Lang } from "../lib/api";

export type LabelKey = keyof typeof labels.en;
export type Labels = Record<LabelKey, string>;

export const LABELS: Record<Lang, Labels> = labels;

/** Fill "{name}" parts: fmt("{n} right", { n: 3 }) -> "3 right". Unknown parts stay visible. */
export function fmt(template: string, parts: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (whole, name: string) => (name in parts ? String(parts[name]) : whole));
}
