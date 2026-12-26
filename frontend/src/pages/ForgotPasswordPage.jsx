import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertCircle, CheckCircle2, ArrowLeft, Mail } from 'lucide-react'
import Logo from '../components/Logo'
import Button from '../components/Button'
import { requestPasswordReset } from '../services/api'

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSuccess('')

    const cleanEmail = email.trim()
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError('Please enter a valid email address.')
      return
    }

    setSubmitting(true)
    try {
      const data = await requestPasswordReset({ email: cleanEmail })
      setSuccess(
        data?.message ||
          'If an account matches that email address, a password reset link has been sent.'
      )
    } catch (err) {
      setError(err.message || 'Unable to process your request right now. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-[#09090b] text-zinc-100 flex flex-col justify-center px-4 py-12 relative overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute -top-40 left-1/2 -translate-x-1/2 h-[380px] w-[620px] rounded-full bg-emerald-500/[0.07] blur-[120px]"
      />

      <div className="relative mx-auto w-full max-w-md">
        <div className="flex flex-col items-center text-center mb-8">
          <Logo />
          <h1 className="mt-6 text-2xl sm:text-3xl font-semibold tracking-tight text-zinc-50">
            Forgot your password?
          </h1>
          <p className="mt-2 text-sm text-zinc-400">
            Enter your email address and we will send you a link to reset your password.
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.09] bg-[#0f0f12] p-6 sm:p-8 shadow-2xl">
          {error && (
            <div
              role="alert"
              className="mb-5 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 flex items-start gap-2.5 text-sm text-red-200"
            >
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
              <span>{error}</span>
            </div>
          )}

          {success ? (
            <div className="space-y-5">
              <div
                role="status"
                className="rounded-xl border border-emerald-500/25 bg-emerald-500/[0.08] px-4 py-4 flex items-start gap-3 text-sm text-emerald-200"
              >
                <CheckCircle2 className="h-5 w-5 shrink-0 mt-0.5 text-emerald-400" />
                <div>
                  <p className="font-medium text-emerald-100">Check your inbox</p>
                  <p className="mt-1 text-emerald-200/90">{success}</p>
                </div>
              </div>

              <p className="text-xs text-zinc-400 leading-relaxed">
                Reset links expire after 30 minutes and can only be used once. If you do not see
                the email, check your spam folder.
              </p>

              <Link
                to="/login"
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg border border-white/[0.1] bg-white/[0.03] px-4 text-sm font-medium text-zinc-100 hover:bg-white/[0.07] transition-colors"
              >
                <ArrowLeft className="h-4 w-4" />
                Back to Sign In
              </Link>
            </div>
          ) : (
            <form onSubmit={handleSubmit} noValidate className="space-y-5">
              <div>
                <label
                  htmlFor="forgot-email"
                  className="block text-xs font-medium text-zinc-300 mb-1.5"
                >
                  Email address
                </label>
                <input
                  id="forgot-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  required
                  className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                />
              </div>

              <Button
                type="submit"
                variant="primary"
                size="lg"
                disabled={submitting}
                className="w-full"
              >
                <Mail className="h-4 w-4" />
                {submitting ? 'Sending reset link…' : 'Send Reset Link'}
              </Button>
            </form>
          )}

          {!success && (
            <p className="mt-6 text-center text-sm text-zinc-400">
              Remembered your password?{' '}
              <Link
                to="/login"
                className="font-medium text-emerald-400 hover:text-emerald-300 transition-colors"
              >
                Sign In
              </Link>
            </p>
          )}
        </div>
      </div>
    </div>
  )
}
