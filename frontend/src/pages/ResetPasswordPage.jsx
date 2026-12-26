import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Eye, EyeOff, AlertCircle, CheckCircle2, ArrowLeft, KeyRound } from 'lucide-react'
import Logo from '../components/Logo'
import Button from '../components/Button'
import { resetPassword } from '../services/api'

export default function ResetPasswordPage() {
  const [searchParams] = useSearchParams()
  const token = (searchParams.get('token') || '').trim()

  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)

  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [success, setSuccess] = useState('')

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSuccess('')

    if (!token) {
      setError('This password reset link is missing a token. Please request a new reset link.')
      return
    }
    if (password.length < 8) {
      setError('Password must be at least 8 characters long.')
      return
    }
    if (!(/[a-zA-Z]/.test(password) && /\d/.test(password))) {
      setError('Password must contain at least one letter and one number.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setSubmitting(true)
    try {
      const data = await resetPassword({
        token,
        password,
        confirm_password: confirmPassword,
      })
      setSuccess(
        data?.message ||
          'Your password has been reset successfully. Please sign in with your new password.'
      )
      setPassword('')
      setConfirmPassword('')
    } catch (err) {
      setError(err.message || 'Unable to reset your password. Please request a new reset link.')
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
            Reset your password
          </h1>
          <p className="mt-2 text-sm text-zinc-400">
            Choose a strong new password for your FirstPR account.
          </p>
        </div>

        <div className="rounded-2xl border border-white/[0.09] bg-[#0f0f12] p-6 sm:p-8 shadow-2xl">
          {!token && !success && (
            <div className="space-y-5">
              <div
                role="alert"
                className="rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 flex items-start gap-2.5 text-sm text-red-200"
              >
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
                <span>
                  This password reset link is invalid or incomplete. Please request a new reset
                  link.
                </span>
              </div>
              <Link
                to="/forgot-password"
                className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-emerald-500 px-4 text-sm font-semibold text-zinc-950 hover:bg-emerald-400 transition-colors"
              >
                Request a new reset link
              </Link>
            </div>
          )}

          {success && (
            <div className="space-y-5">
              <div
                role="status"
                className="rounded-xl border border-emerald-500/25 bg-emerald-500/[0.08] px-4 py-4 flex items-start gap-3 text-sm text-emerald-200"
              >
                <CheckCircle2 className="h-5 w-5 shrink-0 mt-0.5 text-emerald-400" />
                <div>
                  <p className="font-medium text-emerald-100">Password updated</p>
                  <p className="mt-1 text-emerald-200/90">{success}</p>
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

          {token && !success && (
            <>
              {error && (
                <div
                  role="alert"
                  className="mb-5 rounded-xl border border-red-500/25 bg-red-500/[0.08] px-4 py-3 flex items-start gap-2.5 text-sm text-red-200"
                >
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5 text-red-400" />
                  <span>{error}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} noValidate className="space-y-5">
                <div>
                  <label
                    htmlFor="reset-password"
                    className="block text-xs font-medium text-zinc-300 mb-1.5"
                  >
                    New password
                  </label>
                  <div className="relative">
                    <input
                      id="reset-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="At least 8 characters (letter + number)"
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

                <div>
                  <label
                    htmlFor="reset-confirm-password"
                    className="block text-xs font-medium text-zinc-300 mb-1.5"
                  >
                    Confirm new password
                  </label>
                  <div className="relative">
                    <input
                      id="reset-confirm-password"
                      type={showConfirmPassword ? 'text' : 'password'}
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Re-enter your new password"
                      required
                      className="h-10 w-full rounded-lg border border-white/[0.1] bg-[#09090b] pl-3.5 pr-10 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-emerald-500/50 focus:outline-none focus:ring-2 focus:ring-emerald-500/20"
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirmPassword((prev) => !prev)}
                      className="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-zinc-400 hover:text-zinc-200 transition-colors cursor-pointer"
                      aria-label={showConfirmPassword ? 'Hide confirm password' : 'Show confirm password'}
                    >
                      {showConfirmPassword ? (
                        <EyeOff className="h-4 w-4" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </button>
                  </div>
                </div>

                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  disabled={submitting}
                  className="w-full"
                >
                  <KeyRound className="h-4 w-4" />
                  {submitting ? 'Updating password…' : 'Reset Password'}
                </Button>
              </form>

              <p className="mt-6 text-center text-sm text-zinc-400">
                <Link
                  to="/login"
                  className="inline-flex items-center gap-1.5 font-medium text-emerald-400 hover:text-emerald-300 transition-colors"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back to Sign In
                </Link>
              </p>
            </>
          )}
        </div>

        <p className="mt-6 text-center text-xs text-zinc-500">
          Resetting your password signs out all existing sessions and keeps any MFA protections in
          place.
        </p>
      </div>
    </div>
  )
}
