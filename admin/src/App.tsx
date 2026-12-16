import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { RequireAdmin, RequireSuperAdmin } from "./auth/RequireAdmin";
import { AdminLayout } from "./components/AdminLayout";
import { AdminUsersPage } from "./pages/AdminUsersPage";
import { AuditLogsPage } from "./pages/AuditLogsPage";
import { CodDiscrepanciesPage } from "./pages/CodDiscrepanciesPage";
import { ComplaintsPage } from "./pages/ComplaintsPage";
import { EscalationsPage } from "./pages/EscalationsPage";
import { FailedHandoversPage } from "./pages/FailedHandoversPage";
import { GlobalLibraryPage } from "./pages/GlobalLibraryPage";
import { LoginPage } from "./pages/LoginPage";
import { ModerationPage } from "./pages/ModerationPage";
import { DashboardOverviewPage } from "./pages/PlaceholderPages";
import { PlatformSettingsPage } from "./pages/PlatformSettingsPage";
import { SellerVerificationPage } from "./pages/SellerVerificationPage";
import { TaxonomyPage } from "./pages/TaxonomyPage";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<RequireAdmin />}>
        <Route element={<AdminLayout />}>
          <Route index element={<DashboardOverviewPage />} />
          <Route path="/verifications" element={<SellerVerificationPage />} />
          <Route path="/global-library" element={<GlobalLibraryPage />} />
          <Route path="/moderation" element={<ModerationPage />} />
          <Route path="/escalations" element={<EscalationsPage />} />
          <Route path="/complaints" element={<ComplaintsPage />} />
          <Route path="/cod-discrepancies" element={<CodDiscrepanciesPage />} />
          <Route path="/failed-handovers" element={<FailedHandoversPage />} />

          <Route element={<RequireSuperAdmin />}>
            <Route path="/admin-users" element={<AdminUsersPage />} />
            <Route path="/platform-settings" element={<PlatformSettingsPage />} />
            <Route path="/taxonomy" element={<TaxonomyPage />} />
            <Route path="/audit-logs" element={<AuditLogsPage />} />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
