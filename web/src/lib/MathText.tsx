/**
 * Renders question text: Markdown-lite (paragraphs, line breaks, **bold**) with
 * $inline$ and $$display$$ LaTeX through KaTeX. KaTeX output is generated from
 * the trusted question bank, and KaTeX escapes text it renders.
 */
import katex from "katex";
import "katex/dist/katex.min.css";
import { Fragment, useMemo, type ReactNode } from "react";

const MATH = /(\$\$[\s\S]+?\$\$|\$[^$\n]+?\$)/g;
const BOLD = /\*\*(.+?)\*\*/g;

function renderPlain(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = [];
  text.split("\n").forEach((line, li) => {
    if (li > 0) out.push(<br key={`${key}-br${li}`} />);
    line.split(BOLD).forEach((part, bi) => {
      if (!part) return;
      out.push(bi % 2 === 1 ? <strong key={`${key}-${li}-${bi}`}>{part}</strong> : <Fragment key={`${key}-${li}-${bi}`}>{part}</Fragment>);
    });
  });
  return out;
}

function renderInline(text: string, key: string): ReactNode[] {
  return text.split(MATH).flatMap((part, i): ReactNode[] => {
    if (!part) return [];
    const k = `${key}-${i}`;
    const display = part.startsWith("$$");
    if (display || (part.startsWith("$") && part.endsWith("$") && part.length > 1)) {
      const tex = display ? part.slice(2, -2) : part.slice(1, -1);
      const html = katex.renderToString(tex, { displayMode: display, throwOnError: false, strict: "ignore" });
      return [<span key={k} dangerouslySetInnerHTML={{ __html: html }} />];
    }
    return renderPlain(part, k);
  });
}

/** Question or option text with maths. `block` splits blank-line paragraphs into <p>. */
export function MathText({ text, block = false }: { text: string; block?: boolean }) {
  const nodes = useMemo(() => {
    if (!block) return renderInline(text, "m");
    return text
      .split(/\n\s*\n/)
      .map((para, i) => (
        <p key={i} className="mb-3 last:mb-0">
          {renderInline(para.trim(), `p${i}`)}
        </p>
      ));
  }, [text, block]);
  return <>{nodes}</>;
}
