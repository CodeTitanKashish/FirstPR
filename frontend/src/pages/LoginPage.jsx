import { useState } from 'react'
import { Link, useNavigate, useLocation, Navigate } from 'react-router-dom'
import { Eye, EyeOff, AlertCircle, CheckCircle2, ArrowRight, ShieldCheck } from 'lucide-react'
import Logo from '../components/Logo'
import Button from '../components/Button'
import { useAuth } from '../context/AuthContext'
import { getSafeRedirectPath } from '../services/api'

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')

export default function LoginPage() {
  const { user, refreshUser, isAuthenticated, loading: authLoading } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const redirectTo = getSafeRedirectPath(location.state?.from, '/dashboard')

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [showPassword, setShowPassword] = useState(false)

  const [mfaRequired, setMfaRequired] = useState(false)
  const [mfaMode, setMfaMode] = useState('totp') // 'totp' | 'recovery'
  const [mfaCode, setMfaCode] = useState('')
  const [recoveryCode, setRecoveryCode] = useState('')

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  if (!authLoading && isAuthenticated) {
    return <Navigate to={user?.role === 'owner' ? '/owner' : redirectTo} replace />
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSuccess('')

    const cleanEmail = email.trim()
    if (!cleanEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError('Please enter a valid email address.')
      return
    }
    if (!password) {
      setError('Please enter your password.')
      return
    }

    const body = {
      email: cleanEmail,
      password,
      remember_me: rememberMe,
    }

    if (mfaRequired) {
      if (mfaMode === 'totp') {
        const cleanTotp = mfaCode.trim()
        if (!/^\d{6}$/.test(cleanTotp)) {
          setError('Please enter the 6-digit authenticator code.')
          return
        }
        body.mfa_code = cleanTotp
      } else {
        const cleanRecovery = recoveryCode.trim()
        if (!cleanRecovery) {
          setError('Please enter a single-use recovery code.')
          return
        }
        body.recovery_code = cleanRecovery
      }
    }

    setSubmitting(true)
    try {
      const response = await fetch(`${API_BASE}/api/auth/login`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(body),
      })

      let payload = null
      try {
        payload = await response.json()
      } catch {
        payload = null
      }

      if (response.status === 401 && response.headers.get('X-MFA-Required')?.toLowerCase() === 'true') {
        setMfaRequired(true)
        setError(
          mfaRequired
            ? payload?.detail || 'Invalid verification code. Please try again.'
            : 'Enter your 6-digit authenticator code or a recovery code to finish signing in.'
        )
        return
      }

      if (!response.ok) {
        setError(payload?.detail || 'Unable to sign in. Please try again.')
        return
      }

      // Never retain MFA or recovery codes in component state after success.
      setMfaCode('')
      setRecoveryCode('')
      setMfaRequired(false)
      const isOwner = payload?.role === 'owner'
      const target = isOwner ? '/owner' : redirectTo
      await refreshUser()
      setSuccess(
        isOwner
          ? 'Signed in successfully. Redirecting to the Owner Console…'
          : 'Signed in successfully. Redirecting to your workspace…'
      )
      navigate(target, { replace: true })
    } catch {
      setError('Unable to reach the FirstPR server. Please check your connection and try again.')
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
            Welcome back
          </h1>
          <p className="mt-2 text-sm text-zinc-400">
            Sign in to your FirstPR account to continue your open-source journey.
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

          {success && (
            <div
              role="status"
              className="mb-5 rounded-xl border border-emerald-500/25 bg-emerald-500/[0.08] px-4 py-3 flex items-start gap-2.5 text-sm text-emerald-200"
            >
              <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5 text-emerald-400" />
              <span>{success}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate className="space-y-5">
            <div>
              <label
                htmlFor="login-email"
                className="block text-xs font-medium text-zinc-300 mb-1.5"
              >
                Email address
              </label>
              <input
                id="login-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                required
                className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
              />
            </div>

            <div>
              <div className="flex items-center justify-between gap-2 mb-1.5">
                <label
                  htmlFor="login-password"
                  className="block text-xs font-medium text-zinc-300"
                >
                  Password
                </label>
                <Link
                  to="/forgot-password"
                  className="text-xs font-medium text-emerald-400 hover:text-emerald-300 transition-colors"
                >
                  Forgot password?
                </Link>
              </div>
              <div className="relative">
                <input
                  id="login-password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter your password"
                  required
                  className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] pl-3.5 pr-10 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-200 transition-colors cursor-pointer"
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                >
                  {showPassword ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {mfaRequired && (
              <div className="rounded-xl border border-amber-500/25 bg-amber-500/[0.06] p-4 space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-200">
                    <ShieldCheck className="h-3.5 w-3.5 text-amber-400" />
                    Two-Factor Verification
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setError('')
                      setMfaCode('')
                      setRecoveryCode('')
                      setMfaMode((prev) => (prev === 'totp' ? 'recovery' : 'totp'))
                    }}
                    className="text-[11px] font-medium text-amber-300 hover:text-amber-200 underline underline-offset-2 cursor-pointer"
                  >
                    {mfaMode === 'totp' ? 'Use recovery code' : 'Use authenticator code'}
                  </button>
                </div>

                {mfaMode === 'totp' ? (
                  <div>
                    <label
                      htmlFor="login-mfa-code"
                      className="block text-xs font-medium text-zinc-300 mb-1.5"
                    >
                      6-digit authenticator code
                    </label>
                    <input
                      id="login-mfa-code"
                      type="text"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      maxLength={6}
                      value={mfaCode}
                      onChange={(e) => setMfaCode(e.target.value)}
                      placeholder="123456"
                      className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3.5 text-sm font-mono tracking-widest text-zinc-100 placeholder:text-zinc-500 focus:border-amber-500/50 focus:outline-none focus:ring-2 focus:ring-amber-500/20"
                    />
                  </div>
                ) : (
                  <div>
                    <label
                      htmlFor="login-recovery-code"
                      className="block text-xs font-medium text-zinc-300 mb-1.5"
                    >
                      Single-use recovery code
                    </label>
                    <input
                      id="login-recovery-code"
                      type="text"
                      autoComplete="off"
                      value={recoveryCode}
                      onChange={(e) => setRecoveryCode(e.target.value)}
                      placeholder="Enter recovery code"
                      className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] px-3.5 text-sm font-mono text-zinc-100 placeholder:text-zinc-500 focus:border-amber-500/50 focus:outline-none focus:ring-2 focus:ring-amber-500/20"
                    />
                  </div>
                )}
              </div>
            )}

            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor="login-remember"
                className="inline-flex items-center gap-2 text-xs text-zinc-300 cursor-pointer select-none"
              >
                <input
                  id="login-remember"
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                  className="h-4 w-4 rounded border-white/20 bg-zinc-900 text-emerald-500 accent-emerald-500"
                />
                <span>Keep me signed in for 30 days</span>
              </label>
            </div>

            <Button
              type="submit"
              variant="primary"
              size="lg"
              disabled={submitting}
              className="w-full"
            >
              {submitting
                ? 'Signing in…'
                : mfaRequired
                ? 'Verify & Sign In'
                : 'Sign In'}
              {!submitting && <ArrowRight className="h-4 w-4" />}
            </Button>
          </form>

          <p className="mt-6 text-center text-sm text-zinc-400">
            New to FirstPR?{' '}
            <Link
              to="/signup"
              state={location.state}
              className="font-medium text-emerald-400 hover:text-emerald-300 transition-colors"
            >
              Create an account
            </Link>
          </p>
        </div>

        <p className="mt-6 text-center text-xs text-zinc-500">
          Sessions are secured with HttpOnly cookies and Argon2id password hashing.{' '}
          <Link to="/explore" className="text-zinc-400 hover:text-zinc-200 underline underline-offset-4">
            Continue as guest
          </Link>
        </p>
      </div>
    </div>
  )
}
