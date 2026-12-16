import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import { RequireAdmin, RequireSuperAdmin } from "./auth/RequireAdmin";
import { AdminLayout } from "./components/AdminLayout";
import { LoginPage } from "./pages/LoginPage";
import {
  AdminUsersPage,
  AuditLogsPage,
  CodDiscrepanciesPage,
  ComplaintsPage,
  DashboardOverviewPage,
  EscalationsPage,
  FailedHandoversPage,
  GlobalLibraryPage,
  PlatformSettingsPage,
  SellerVerificationPage,
  TaxonomyPage,
} from "./pages/PlaceholderPages";

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route element={<RequireAdmin />}>
        <Route element={<AdminLayout />}>
          <Route index element={<DashboardOverviewPage />} />
          <Route path="/verifications" element={<SellerVerificationPage />} />
          <Route path="/global-library" element={<GlobalLibraryPage />} />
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
