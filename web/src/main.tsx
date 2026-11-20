import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router";
import "./index.css";
import { Landing } from "./pages/Landing";
import { NotFound } from "./pages/NotFound";
import { Loading } from "./components/ui";

// Each page is its own chunk, so a student's phone downloads only the test page (and KaTeX).
const Teacher = lazy(() => import("./pages/Teacher").then((m) => ({ default: m.Teacher })));
const TeacherPaper = lazy(() => import("./pages/TeacherPaper").then((m) => ({ default: m.TeacherPaper })));
const Demo = lazy(() => import("./pages/Demo").then((m) => ({ default: m.Demo })));
const StudentTest = lazy(() => import("./pages/StudentTest").then((m) => ({ default: m.StudentTest })));
const BlueprintExplainer = lazy(() =>
  import("./pages/BlueprintExplainer").then((m) => ({ default: m.BlueprintExplainer })),
);

// After a new deploy, an open tab may ask for a page chunk that no longer exists. Reload once to get the new build.
window.addEventListener("vite:preloadError", (event) => {
  event.preventDefault();
  if (sessionStorage.getItem("telescore-reloaded") !== "1") {
    sessionStorage.setItem("telescore-reloaded", "1");
    window.location.reload();
  }
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Suspense fallback={<Loading />}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/demo" element={<Demo />} />
          <Route path="/teacher" element={<Teacher />} />
          <Route path="/teacher/papers/:paperId" element={<TeacherPaper />} />
          <Route path="/p/:paperId" element={<StudentTest />} />
          <Route path="/blueprint" element={<BlueprintExplainer />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  </StrictMode>,
);
