import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertCircle, CheckCircle2, Loader2, ArrowLeft } from 'lucide-react'
import Logo from '../components/Logo'
import { confirmEmailVerification } from '../services/api'

const MIN_TOKEN_LENGTH = 16
const MAX_TOKEN_LENGTH = 200

export default function VerifyEmailPage() {
  const [searchParams] = useSearchParams()
  const token = (searchParams.get('token') || '').trim()
  const hasSubmittedRef = useRef(false)

  const [status, setStatus] = useState(() => {
    if (!token || token.length < MIN_TOKEN_LENGTH || token.length > MAX_TOKEN_LENGTH) {
      return 'invalid'
    }
    return 'loading'
  })
  const [message, setMessage] = useState(() => {
    if (!token) {
      return 'This email verification link is missing a token. Please request a new verification email.'
    }
    if (token.length < MIN_TOKEN_LENGTH || token.length > MAX_TOKEN_LENGTH) {
      return 'This email verification link is invalid or incomplete. Please request a new verification email.'
    }
    return ''
  })

  useEffect(() => {
    if (status !== 'loading' || hasSubmittedRef.current) {
      return
    }
    // Guard against React StrictMode invoking the single-use token confirmation twice.
    hasSubmittedRef.current = true

    let active = true
    confirmEmailVerification({ token })
      .then((data) => {
        if (!active) return
        setStatus('success')
        setMessage(data?.message || 'Your email address has been verified successfully.')
      })
      .catch((err) => {
        if (!active) return
        setStatus('error')
        setMessage(
          err?.message ||
            'This email verification link is invalid or has expired. Please request a new one.'
        )
      })

    return () => {
      active = false
    }
  }, [status, token])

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
            Email verification
          </h1>
          <p className="mt-2 text-sm text-zinc-400">
            Confirming your email address for your FirstPR account.
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.09] bg-[#0f0f12] p-6 sm:p-8 shadow-2xl">
          {status === 'loading' && (
            <div
              role="status"
              className="rounded-xl border border-white/[0.08] bg-white/[0.02] px-4 py-6 flex flex-col items-center text-center gap-3"
            >
              <Loader2 className="h-6 w-6 animate-spin text-emerald-400" />
              <div>
                <p className="text-sm font-medium text-zinc-100">Verifying your email…</p>
                <p className="mt-1 text-xs text-zinc-400">This will only take a moment.</p>
              </div>
            </div>
          )}

          {status === 'success' && (
            <div className="space-y-5">
              <div
                role="status"
                className="rounded-xl border border-emerald-500/25 bg-emerald-500/[0.08] px-4 py-4 flex items-start gap-3 text-sm text-emerald-200"
              >
                <CheckCircle2 className="h-5 w-5 shrink-0 mt-0.5 text-emerald-400" />
                <div>
                  <p className="font-medium text-emerald-100">Email verified</p>
                  <p className="mt-1 text-emerald-200/90">{message}</p>
                </div>
              </div>
              <Link
                to="/login"
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 transition-colors"
              >
                Continue to Sign In
              </Link>
            </div>
          )}

          {(status === 'invalid' || status === 'error') && (
            <div className="space-y-5">
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-4 flex items-start gap-3 text-sm text-red-200"
              >
                <AlertCircle className="h-5 w-5 shrink-0 mt-0.5 text-red-400" />
                <div>
                  <p className="font-medium text-red-100">Verification failed</p>
                  <p className="mt-1 text-red-200/90">{message}</p>
                </div>
              </div>
              <Link
                to="/login"
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg border border-white/[0.1] bg-white/[0.03] px-4 text-sm font-medium text-zinc-100 hover:bg-white/[0.07] transition-colors"
              >
                <ArrowLeft className="h-4 w-4" />
                Back to Sign In
              </Link>
            </div>
          )}
        </div>

        <p className="mt-6 text-center text-xs text-zinc-500">
          Verification links are single-use and do not grant administrator or owner privileges.
        </p>
      </div>
    </div>
  )
}
