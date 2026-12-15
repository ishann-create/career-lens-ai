import { useNavigate } from 'react-router-dom'
import { FinalCTA } from '../components/landing/FinalCTA'
import { Features } from '../components/landing/Features'
import { Hero } from '../components/landing/Hero'
import { HowItWorks } from '../components/landing/HowItWorks'
import { ProductPreview } from '../components/landing/ProductPreview'
import { Footer } from '../components/layout/Footer'
import { Navbar } from '../components/layout/Navbar'

function LandingPage() {
  const navigate = useNavigate()
  const openAnalysis = () => navigate('/analyze')

  return (
    <div id="top" className="min-h-screen bg-background text-heading">
      <Navbar onStartAnalysis={openAnalysis} />
      <main id="main-content" tabIndex={-1}>
        <Hero onStartAnalysis={openAnalysis} />
        <ProductPreview className="px-4 pb-14 sm:px-6 sm:pb-16" />
        <Features />
        <HowItWorks />
        <FinalCTA onStartAnalysis={openAnalysis} />
      </main>
      <Footer />
    </div>
  )
}

export default LandingPage
