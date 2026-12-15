import { FileText, BrainCircuit, BriefcaseBusiness } from 'lucide-react'

function App() {
  const features = [
    {
      icon: FileText,
      title: 'Resume Analysis',
      description: 'Understand your resume and discover missing skills.',
    },
    {
      icon: BrainCircuit,
      title: 'AI Recommendations',
      description: 'Get personalized career improvement suggestions.',
    },
    {
      icon: BriefcaseBusiness,
      title: 'Interview Preparation',
      description: 'Practice interview questions tailored to your role.',
    },
  ]

  return (
    <main className="min-h-screen bg-slate-50 px-6 py-16">
      <div className="mx-auto max-w-5xl">

        <div className="text-center">
          <h1 className="text-5xl font-bold tracking-tight text-slate-900">
            CareerLens <span className="text-indigo-600">AI</span>
          </h1>

          <p className="mt-5 text-lg text-slate-500">
            Discover your strengths. Close skill gaps.
            Prepare for your next opportunity.
          </p>
        </div>

        <div className="mt-14 grid gap-6 md:grid-cols-3">
          {features.map((feature) => {
            const Icon = feature.icon

            return (
              <div
                key={feature.title}
                className="rounded-2xl border border-slate-200 bg-white p-7 shadow-sm"
              >
                <div className="mb-5 w-fit rounded-xl bg-indigo-50 p-3">
                  <Icon size={28} className="text-indigo-600" />
                </div>

                <h2 className="text-xl font-semibold text-slate-900">
                  {feature.title}
                </h2>

                <p className="mt-3 leading-7 text-slate-500">
                  {feature.description}
                </p>
              </div>
            )
          })}
        </div>

        <div className="mt-12 text-center">
          <span className="rounded-full bg-emerald-100 px-5 py-2 text-sm font-medium text-emerald-700">
            Frontend running successfully
          </span>
        </div>

      </div>
    </main>
  )
}

export default App