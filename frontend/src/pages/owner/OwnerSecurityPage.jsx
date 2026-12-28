import { useState } from 'react'
import { ShieldCheck, Mail, KeyRound, CheckCircle2, AlertCircle } from 'lucide-react'
import OwnerLayout from '../../components/OwnerLayout'
import Button from '../../components/Button'
import { useAuth } from '../../context/AuthContext'
import {
  consumeOwnerRecoveryCode,
  enrollOwnerMfa,
  requestOwnerEmailVerification,
  verifyOwnerMfa,
} from '../../services/api'

export default function OwnerSecurityPage() {
  const { user, refreshUser } = useAuth()

  const [emailMsg, setEmailMsg] = useState('')
  const [emailErr, setEmailErr] = useState('')
  const [emailBusy, setEmailBusy] = useState(false)

  const [enrollData, setEnrollData] = useState(null)
  const [totpCode, setTotpCode] = useState('')
  const [recoveryCodes, setRecoveryCodes] = useState([])
  const [mfaMsg, setMfaMsg] = useState('')
  const [mfaErr, setMfaErr] = useState('')
  const [mfaBusy, setMfaBusy] = useState(false)

  const [consumeInput, setConsumeInput] = useState('')
  const [consumeMsg, setConsumeMsg] = useState('')
  const [consumeErr, setConsumeErr] = useState('')
  const [consumeBusy, setConsumeBusy] = useState(false)

  const handleRequestEmail = async () => {
    setEmailBusy(true)
    setEmailMsg('')
    setEmailErr('')
    try {
      const res = await requestOwnerEmailVerification()
      setEmailMsg(res.message || 'Verification email sent.')
    } catch (err) {
      setEmailErr(err.message || 'Could not send verification email.')
    } finally {
      setEmailBusy(false)
    }
  }

  const handleEnroll = async () => {
    setMfaBusy(true)
    setMfaErr('')
    setMfaMsg('')
    try {
      const res = await enrollOwnerMfa()
      setEnrollData(res)
    } catch (err) {
      setMfaErr(err.message || 'Could not start MFA enrollment.')
    } finally {
      setMfaBusy(false)
    }
  }

  const handleVerify = async (event) => {
    event.preventDefault()
    setMfaBusy(true)
    setMfaErr('')
    setMfaMsg('')
    try {
      const res = await verifyOwnerMfa({ code: totpCode.trim() })
      setRecoveryCodes(res.recovery_codes || [])
      setEnrollData(null)
      setTotpCode('')
      setMfaMsg('MFA enabled. Save these single-use recovery codes securely — they will not be shown again.')
      if (refreshUser) await refreshUser()
    } catch (err) {
      setMfaErr(err.message || 'Invalid TOTP verification code.')
    } finally {
      setMfaBusy(false)
    }
  }

  const handleConsumeRecovery = async (event) => {
    event.preventDefault()
    setConsumeBusy(true)
    setConsumeErr('')
    setConsumeMsg('')
    try {
      const res = await consumeOwnerRecoveryCode({ code: consumeInput.trim() })
      setConsumeMsg(res.message || 'Recovery code accepted and invalidated.')
      setConsumeInput('')
    } catch (err) {
      setConsumeErr(err.message || 'Invalid or already-used recovery code.')
    } finally {
      setConsumeBusy(false)
    }
  }

  return (
    <OwnerLayout
      allowUnverifiedOwner
      title="Owner Security"
      subtitle="Verify the sole owner email, enroll RFC 6238 TOTP MFA, and manage single-use recovery codes."
    >
      <div className="space-y-6">
        {/* Email Verification */}
        <section className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6 space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              <Mail className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <h2 className="text-base font-semibold text-zinc-100">Email Verification</h2>
                <p className="mt-1 text-sm text-zinc-400">
                  Required alongside MFA before protected owner endpoints unlock.
                </p>
              </div>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-xs font-mono ${
                user?.email_verified
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              }`}
            >
              {user?.email_verified ? 'Verified' : 'Unverified'}
            </span>
          </div>

          {emailMsg && (
            <p className="flex items-center gap-2 text-xs text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" /> {emailMsg}
            </p>
          )}
          {emailErr && (
            <p className="flex items-center gap-2 text-xs text-red-300">
              <AlertCircle className="h-3.5 w-3.5" /> {emailErr}
            </p>
          )}

          {!user?.email_verified && (
            <Button variant="primary" size="sm" onClick={handleRequestEmail} disabled={emailBusy}>
              {emailBusy ? 'Sending…' : 'Send Verification Email'}
            </Button>
          )}
        </section>

        {/* TOTP MFA */}
        <section className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6 space-y-4">
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              <ShieldCheck className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
              <div>
                <h2 className="text-base font-semibold text-zinc-100">TOTP Multi-Factor Authentication</h2>
                <p className="mt-1 text-sm text-zinc-400">
                  Use any authenticator app (RFC 6238, 6 digits, 30s period).
                </p>
              </div>
            </div>
            <span
              className={`rounded-full border px-2.5 py-0.5 text-xs font-mono ${
                user?.mfa_enabled
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
              }`}
            >
              {user?.mfa_enabled ? 'Active' : 'Not Enrolled'}
            </span>
          </div>

          {mfaMsg && (
            <p className="flex items-center gap-2 text-xs text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" /> {mfaMsg}
            </p>
          )}
          {mfaErr && (
            <p className="flex items-center gap-2 text-xs text-red-300">
              <AlertCircle className="h-3.5 w-3.5" /> {mfaErr}
            </p>
          )}

          {!user?.mfa_enabled && !enrollData && (
            <Button variant="primary" size="sm" onClick={handleEnroll} disabled={mfaBusy}>
              {mfaBusy ? 'Starting…' : 'Start MFA Enrollment'}
            </Button>
          )}

          {enrollData && (
            <div className="space-y-4 rounded-xl border border-white/[0.08] bg-zinc-900/50 p-4">
              <div>
                <p className="text-xs text-zinc-400">Enter this secret in your authenticator app:</p>
                <code className="mt-1.5 block rounded-lg bg-[#09090b] border border-white/[0.08] px-3 py-2 text-xs font-mono text-amber-300 break-all">
                  {enrollData.secret}
                </code>
              </div>
              <form onSubmit={handleVerify} className="flex flex-col sm:flex-row gap-2">
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  placeholder="6-digit code"
                  className="h-10 flex-1 rounded-lg border border-white/[0.1] bg-[#09090b] px-3.5 text-sm font-mono text-zinc-100"
                />
                <Button type="submit" variant="primary" size="md" disabled={mfaBusy || totpCode.trim().length !== 6}>
                  Verify &amp; Enable MFA
                </Button>
              </form>
            </div>
          )}

          {recoveryCodes.length > 0 && (
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/[0.06] p-4 space-y-3">
              <p className="text-xs font-semibold text-amber-200">
                Single-Use Recovery Codes (shown once — store offline safely)
              </p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                {recoveryCodes.map((c) => (
                  <code key={c} className="rounded-lg bg-[#09090b] border border-white/[0.1] px-2.5 py-1.5 text-center text-xs font-mono text-zinc-100">
                    {c}
                  </code>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Recovery Code Test / Invalidation */}
        <section className="rounded-2xl border border-white/[0.08] bg-[#0f0f12] p-6 space-y-4">
          <div className="flex items-start gap-3">
            <KeyRound className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <h2 className="text-base font-semibold text-zinc-100">Consume Recovery Code</h2>
              <p className="mt-1 text-sm text-zinc-400">
                Validate and permanently invalidate one unused recovery code.
              </p>
            </div>
          </div>
          <form onSubmit={handleConsumeRecovery} className="flex flex-col sm:flex-row gap-2">
            <input
              type="text"
              value={consumeInput}
              onChange={(e) => setConsumeInput(e.target.value)}
              placeholder="Enter recovery code"
              className="h-10 flex-1 rounded-lg border border-white/[0.1] bg-[#09090b] px-3.5 text-sm font-mono text-zinc-100"
            />
            <Button type="submit" variant="secondary" size="md" disabled={consumeBusy || !consumeInput.trim()}>
              {consumeBusy ? 'Checking…' : 'Consume Code'}
            </Button>
          </form>
          {consumeMsg && <p className="text-xs text-emerald-300">{consumeMsg}</p>}
          {consumeErr && <p className="text-xs text-red-300">{consumeErr}</p>}
        </section>
      </div>
    </OwnerLayout>
  )
}
