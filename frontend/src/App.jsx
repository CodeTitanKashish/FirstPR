import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { AuthProvider } from './context/AuthContext'
import LandingPage from './pages/LandingPage'
import DashboardPage from './pages/DashboardPage'
import ExplorePage from './pages/ExplorePage'
import IssuesPage from './pages/IssuesPage'
import SavedRepositoriesPage from './pages/SavedRepositoriesPage'
import BookmarkedIssuesPage from './pages/BookmarkedIssuesPage'
import SuggestionsPage from './pages/SuggestionsPage'
import ContributionsPage from './pages/ContributionsPage'
import PullRequestsPage from './pages/PullRequestsPage'
import LoginPage from './pages/LoginPage'
import SignupPage from './pages/SignupPage'
import ForgotPasswordPage from './pages/ForgotPasswordPage'
import ResetPasswordPage from './pages/ResetPasswordPage'
import VerifyEmailPage from './pages/VerifyEmailPage'
import OwnerOverviewPage from './pages/owner/OwnerOverviewPage'
import OwnerUsersPage from './pages/owner/OwnerUsersPage'
import OwnerInvitationsPage from './pages/owner/OwnerInvitationsPage'
import OwnerAuditPage from './pages/owner/OwnerAuditPage'
import OwnerSecurityPage from './pages/owner/OwnerSecurityPage'
import OwnerSystemPage from './pages/owner/OwnerSystemPage'

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route path="/verify-email" element={<VerifyEmailPage />} />
          <Route path="/owner" element={<OwnerOverviewPage />} />
          <Route path="/owner/users" element={<OwnerUsersPage />} />
          <Route path="/owner/invitations" element={<OwnerInvitationsPage />} />
          <Route path="/owner/audit" element={<OwnerAuditPage />} />
          <Route path="/owner/security" element={<OwnerSecurityPage />} />
          <Route path="/owner/system" element={<OwnerSystemPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/explore" element={<ExplorePage />} />
          <Route path="/issues" element={<IssuesPage />} />
          <Route path="/saved" element={<SavedRepositoriesPage />} />
          <Route path="/bookmarks" element={<BookmarkedIssuesPage />} />
          <Route path="/suggestions" element={<SuggestionsPage />} />
          <Route path="/contributions" element={<ContributionsPage />} />
          <Route path="/pull-requests" element={<PullRequestsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
