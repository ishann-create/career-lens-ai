export function buildPdfFilename(jobTitle: string | null, generatedAt: string): string {
  const title = (jobTitle ?? '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^a-zA-Z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 70)
    .replace(/-+$/g, '')
  const date = new Date(generatedAt)
  const datePart = Number.isNaN(date.getTime()) ? 'undated' : date.toISOString().slice(0, 10)
  return `CareerLens-${title || 'Analysis'}-${datePart}.pdf`
}
