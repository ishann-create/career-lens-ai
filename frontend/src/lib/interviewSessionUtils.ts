/** Return the zero-based question position for the first question not marked practiced. */
export function getFirstUnpracticedQuestionIndex(
  questions: readonly { id: number }[],
  practicedQuestionIds: readonly number[],
): number | null {
  const practicedIds = new Set(practicedQuestionIds)
  const index = questions.findIndex((question) => !practicedIds.has(question.id))
  return index === -1 ? null : index
}
