# web

The Telescore frontend: React + TypeScript + Vite + Tailwind, KaTeX for maths, `qrcode.react` for
the student link. Built into `dist/`, which the FastAPI app serves; every API call is same-origin
(`/api/...`).

- `src/pages/Landing.tsx`: `/`. Student demo makes a real 5-question paper (class `student-demo`).
- `src/pages/Teacher.tsx`: `/teacher`. Chapter cards (`components/ChapterCard.tsx`), taught
  checkboxes, question count, Make paper, then QR and link (`components/PaperReady.tsx`).
- `src/pages/StudentTest.tsx`: `/p/:paperId`. Nickname, one question per screen, timer, sync.
  State lives in `localStorage` (`lib/testState.ts`) so a refresh loses nothing; unsynced
  responses are sent every 8 s, on every move, and when the page is hidden.
- `src/lib/api.ts`: typed client mirroring the Pydantic models.
- `src/lib/MathText.tsx`: `$...$` / `$$...$$` through KaTeX, plus paragraphs and `**bold**`.

Each page is lazy-loaded, so a student's phone fetches only the test page and KaTeX.

```bash
npm install
npm run dev     # :5173, /api proxied to :8000
npm run build   # tsc type-check, then vite build -> dist/
```
