import React, { Suspense, lazy } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { MotionConfig } from "framer-motion";
import { Toaster } from "sonner";
import { TooltipProvider } from "@/components/ui/radix";
import { useTheme } from "@/components/theme";
import { InspectorSheet } from "@/components/inspector";
import { AppShell } from "@/components/shell";
import "./index.css";

// Route-level code splitting: a candidate only downloads the exam or voice screen,
// never the recruiter app.
const DashboardPage = lazy(() => import("@/pages/Dashboard"));
const InterviewsPage = lazy(() => import("@/pages/Interviews"));
const NewInterviewPage = lazy(() => import("@/pages/NewInterview"));
const QuestionSetsPage = lazy(() => import("@/pages/QuestionSets"));
const NewQuestionSetPage = lazy(() => import("@/pages/NewQuestionSet"));
const QuestionSetPage = lazy(() => import("@/pages/QuestionSet"));
const QuestionBankPage = lazy(() => import("@/pages/QuestionBank"));
const ReviewPage = lazy(() => import("@/pages/Review"));
const ExamPage = lazy(() => import("@/pages/Exam"));
const VoicePage = lazy(() => import("@/pages/Voice"));
const NotFound = lazy(() => import("@/pages/NotFound"));

function ThemedToaster() {
  const { theme } = useTheme();
  return <Toaster theme={theme} position="bottom-right" richColors closeButton />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {/* reducedMotion="user": every motion component honours the OS setting. */}
    <MotionConfig reducedMotion="user">
      <TooltipProvider delayDuration={250}>
        <BrowserRouter basename="/app">
          <Suspense fallback={<div className="min-h-dvh" />}>
            <Routes>
              {/* Recruiter app: sidebar shell */}
              <Route element={<AppShell />}>
                <Route path="/" element={<DashboardPage />} />
                <Route path="/interviews" element={<InterviewsPage />} />
                <Route path="/interviews/new" element={<NewInterviewPage />} />
                <Route path="/sets" element={<QuestionSetsPage />} />
                <Route path="/sets/new" element={<NewQuestionSetPage />} />
                <Route path="/sets/:setId" element={<QuestionSetPage />} />
                <Route path="/bank" element={<QuestionBankPage />} />
                <Route path="/review/:sessionId" element={<ReviewPage />} />
              </Route>
              {/* Candidate screens: full-screen, no recruiter chrome */}
              <Route path="/exam/:sessionId" element={<ExamPage />} />
              <Route path="/voice/:sessionId" element={<VoicePage />} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
          <InspectorSheet />
        </BrowserRouter>
        <ThemedToaster />
      </TooltipProvider>
    </MotionConfig>
  </React.StrictMode>,
);
