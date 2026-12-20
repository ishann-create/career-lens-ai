import { useState } from 'react'
import { ArrowLeft, MessageSquareText } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Alert, Card, CardContent } from '../components/ui'
import { InterviewPractice } from '../components/interviews/InterviewPractice'
import { InterviewSetup } from '../components/interviews/InterviewSetup'
import { InterviewSummary } from '../components/interviews/InterviewSummary'
import { InterviewLoading } from '../components/interviews/InterviewLoading'
import { WorkspaceEmptyState } from '../components/workspace/WorkspaceEmptyState'
import { useAnalysis } from '../context/useAnalysis'

function InterviewPage() {
  const [externalAiConsent, setExternalAiConsent] = useState(false)
  const {
    result,
    interviewInputAvailable,
    interviewDifficulty,
    interviewQuestionCount,
    includeInterviewAnswers,
    interviewStatus,
    interviewView,
    interviewResponse,
    interviewError,
    interviewCurrentIndex,
    interviewAnswers,
    practicedQuestionIds,
    revealedHintIds,
    viewedHintIds,
    revealedSampleAnswerIds,
    viewedSampleAnswerIds,
    setInterviewDifficulty,
    setInterviewQuestionCount,
    setIncludeInterviewAnswers,
    generateInterview,
    cancelInterviewGeneration,
    setInterviewView,
    setInterviewCurrentIndex,
    continueInterviewPractice,
    reviewInterviewQuestions,
    setInterviewAnswer,
    setQuestionPracticed,
    toggleInterviewHint,
    toggleInterviewSampleAnswer,
    startNewInterviewSession,
  } = useAnalysis()
  const isBusy = interviewStatus === 'generating'

  if (!result) {
    return (
      <section aria-labelledby="interview-heading" className="grid gap-6">
        <PageHeading />
        <WorkspaceEmptyState
          icon={MessageSquareText}
          title="Start with a resume analysis"
          description="Interview questions will be tailored to the resume and target role analyzed in your current session."
          actionLabel="Start analysis"
          actionTo="/analyze"
        />
      </section>
    )
  }

  const title = result.job_title?.trim() || 'Unspecified role'
  const matchedSkillCount = result.total_matched_unique_skills
  const requiredGapCount = result.missing_required_skills.length
  const canPractice = Boolean(interviewResponse)
  const hasSessionProgress = practicedQuestionIds.length > 0
    || Object.values(interviewAnswers).some((answer) => answer.trim().length > 0)

  function handleRegenerate() {
    if (hasSessionProgress && !window.confirm('If new questions are generated, your current typed answers and practice marks will be replaced. Continue?')) return
    void generateInterview(externalAiConsent)
  }

  function handleStartNewSession() {
    if (hasSessionProgress && !window.confirm('This will discard the current typed answers and practice marks. Start a new session?')) return
    startNewInterviewSession()
  }

  return (
    <section aria-labelledby="interview-heading" className="grid min-w-0 gap-6">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 id="interview-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Interview preparation</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Practice questions tailored to your resume and target role.</p>
        </div>
        <Link to="/results" className="inline-flex min-h-10 items-center gap-2 rounded-control px-3 text-sm font-medium text-secondary hover:bg-subtle hover:text-heading focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">
          <ArrowLeft aria-hidden="true" className="size-4" />Back to results
        </Link>
      </header>

      <Card>
        <CardContent className="grid gap-4 p-4 sm:grid-cols-2 sm:p-5 lg:grid-cols-4">
          <AnalysisValue label="Target role" value={title} />
          <AnalysisValue label="Estimated match" value={result.overall_score === null ? 'Not available' : `${result.overall_score.toFixed(1)}%`} />
          <AnalysisValue label="Matched skills" value={matchedSkillCount.toString()} />
          <AnalysisValue label="Required skill gaps" value={requiredGapCount.toString()} />
        </CardContent>
      </Card>

      {interviewStatus === 'generating' && <InterviewLoading onCancel={cancelInterviewGeneration} />}
      {interviewStatus === 'cancelled' && (
        <Alert variant="information" title="Stopped waiting for questions">
          The browser request was cancelled. The backend may continue local model work until its request finishes.
        </Alert>
      )}
      {interviewStatus === 'error' && interviewError && <Alert variant="error" title="Interview questions could not be generated">{interviewError}</Alert>}
      {!canPractice && result.saved_analysis && interviewStatus !== 'generating' && (
        <Alert variant="information" title="Use saved practice for this report">
          This analysis is saved. Start a persistent interview from its report so questions and answers can be restored after refresh.
          <Link className="ml-1 font-semibold underline underline-offset-2" to={`/history/${encodeURIComponent(result.saved_analysis.id)}`}>Open saved report</Link>
        </Alert>
      )}
      {!interviewInputAvailable && <Alert variant="warning" title="Original analysis inputs are unavailable">Run a new analysis to create an interview session.</Alert>}

      <label className="flex items-start gap-3 rounded-control border border-border bg-white p-4 text-sm text-heading"><input type="checkbox" checked={externalAiConsent} disabled={isBusy} onChange={(event) => setExternalAiConsent(event.currentTarget.checked)} className="mt-0.5 size-4 accent-indigo-700"/><span>Allow Groq to process minimized career data if Groq is configured.<span className="mt-1 block text-xs leading-5 text-secondary">Only role category and selected skill topics/classifications are sent; resume text, job description and practice answers are excluded. Without consent, Groq selection uses deterministic questions.</span></span></label>

      {canPractice && interviewView === 'summary' && interviewResponse ? (
        <InterviewSummary
          response={interviewResponse}
          answers={interviewAnswers}
          practicedIds={practicedQuestionIds}
          viewedHintIds={viewedHintIds}
          viewedSampleAnswerIds={viewedSampleAnswerIds}
          busy={isBusy}
          onReview={() => { reviewInterviewQuestions() }}
          onContinue={() => { continueInterviewPractice() }}
          onRegenerate={handleRegenerate}
          onStartNew={handleStartNewSession}
        />
      ) : canPractice && interviewResponse ? (
        <InterviewPractice
          response={interviewResponse}
          currentIndex={Math.min(interviewCurrentIndex, interviewResponse.questions.length - 1)}
          answers={interviewAnswers}
          practicedIds={practicedQuestionIds}
          revealedHintIds={revealedHintIds}
          revealedSampleAnswerIds={revealedSampleAnswerIds}
          viewedCount={viewedHintIds.length}
          includeAnswers={includeInterviewAnswers}
          busy={isBusy}
          onIndexChange={setInterviewCurrentIndex}
          onAnswerChange={setInterviewAnswer}
          onPracticedChange={setQuestionPracticed}
          onHintToggle={toggleInterviewHint}
          onSampleAnswerToggle={toggleInterviewSampleAnswer}
          onSummary={() => setInterviewView('summary')}
          onRegenerate={handleRegenerate}
        />
      ) : result.saved_analysis ? null : (
        <InterviewSetup
          difficulty={interviewDifficulty}
          questionCount={interviewQuestionCount}
          includeAnswers={includeInterviewAnswers}
          busy={isBusy}
          canGenerate={interviewInputAvailable}
          onDifficultyChange={setInterviewDifficulty}
          onQuestionCountChange={setInterviewQuestionCount}
          onIncludeAnswersChange={setIncludeInterviewAnswers}
          onGenerate={() => void generateInterview(externalAiConsent)}
        />
      )}
    </section>
  )
}

function PageHeading() {
  return (
    <header>
      <h1 id="interview-heading" className="text-2xl font-semibold tracking-tight text-heading sm:text-[28px]">Interview preparation</h1>
      <p className="mt-2 max-w-2xl text-sm leading-6 text-secondary">Practice questions tailored to your resume and target role.</p>
    </header>
  )
}

function AnalysisValue({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 border-l border-border pl-3 first:border-0 first:pl-0">
      <p className="text-xs text-muted">{label}</p>
      <p className="mt-1 break-words text-sm font-medium text-heading">{value}</p>
    </div>
  )
}

export default InterviewPage
