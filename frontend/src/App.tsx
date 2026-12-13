import { PasswordGate } from "./components/password";
import { DialogHost } from "./components/dialogs";
import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { useI18n } from "./i18n";
import { Layout } from "./components/Layout";
import { TelegramGate } from "./components/telegram";
import { Empty, Spinner } from "./components/ui";
import AuditPage from "./pages/Audit";
import ApprovalsPage, { ApprovalNotice } from "./pages/Approvals";
import DashboardPage from "./pages/Dashboard";
import DebtorsPage from "./pages/Debtors";
import InstallationDetailPage from "./pages/InstallationDetail";
import InstallationsPage from "./pages/Installations";
import LeadDetailPage from "./pages/LeadDetail";
import LeadsPage from "./pages/Leads";
import LoginPage from "./pages/Login";
import PaymentsPage from "./pages/Payments";
import AnalyticsPage from "./pages/Analytics";
import ChatsPage from "./pages/Chats";
import AccountsPage from "./pages/Accounts";
import ExpensesPage from "./pages/Expenses";
import HrPage from "./pages/Hr";
import ReportsPage from "./pages/Reports";
import RolesPage from "./pages/Roles";
import SecurityPage from "./pages/Security";
import SettingsPage from "./pages/Settings";
import SupportPage, { SupportDetailPage } from "./pages/Support";
import TasksPage from "./pages/Tasks";
import TeamPage from "./pages/Team";

function Guard({ perm, children }: { perm: string | string[]; children: ReactNode }) {
  const { can } = useAuth();
  const { t } = useI18n();
  if (!(Array.isArray(perm) ? perm.some(can) : can(perm))) return <Empty>{t("access.noSection")}</Empty>;
  return <>{children}</>;
}

/** First page the user may open: leads for call operators, dashboard for the rest. */
function Home() {
  const { can } = useAuth();
  const { t } = useI18n();
  if (can("customers.view")) return <DashboardPage />;
  if (can("leads.view")) return <Navigate to="/leads" replace />;
  if (can("reports.view")) return <Navigate to="/reports" replace />;
  return <Empty>{t("access.noRole")}</Empty>;
}

export default function App() {
  const { me, ready } = useAuth();
  const { t } = useI18n();
  if (!ready) return <Spinner />;
  if (!me) return <LoginPage />;
  if (me.security_warning === "link_telegram") return <TelegramGate />;
  return (
    <>
    {/* above every page modal: a save can ask for the password or a confirm while its form is still open */}
    <div className="top-layer"><PasswordGate /><DialogHost /></div>
    <ApprovalNotice />
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="installations" element={<Guard perm="customers.view"><InstallationsPage /></Guard>} />
        <Route path="installations/:id" element={<Guard perm="customers.view"><InstallationDetailPage /></Guard>} />
        <Route path="payments" element={<Guard perm="payments.view"><PaymentsPage /></Guard>} />
        <Route path="debtors" element={<Guard perm="customers.view"><DebtorsPage /></Guard>} />
        <Route path="leads" element={<Guard perm="leads.view"><LeadsPage /></Guard>} />
        <Route path="leads/:id" element={<Guard perm="leads.view"><LeadDetailPage /></Guard>} />
        <Route path="tasks" element={<Guard perm="tasks.view"><TasksPage /></Guard>} />
        <Route path="support" element={<Guard perm="support.view"><SupportPage /></Guard>} />
        <Route path="support/:id" element={<Guard perm="support.view"><SupportDetailPage /></Guard>} />
        <Route path="reports" element={<Guard perm="reports.view"><ReportsPage /></Guard>} />
        <Route path="analytics" element={<Guard perm="reports.view"><AnalyticsPage /></Guard>} />
        <Route path="accounts" element={<Guard perm="accounts.view"><AccountsPage /></Guard>} />
        <Route path="expenses" element={<Guard perm="expenses.view"><ExpensesPage /></Guard>} />
        <Route path="hr" element={<Guard perm="hr.view"><HrPage /></Guard>} />
        <Route path="chats" element={<ChatsPage />} />
        <Route path="team" element={<Guard perm="users.view"><TeamPage /></Guard>} />
        <Route path="roles" element={<Guard perm="roles.manage"><RolesPage /></Guard>} />
        <Route path="settings" element={<Guard perm="tariffs.manage"><SettingsPage /></Guard>} />
        <Route path="security" element={<SecurityPage />} />
        <Route path="approvals" element={<ApprovalsPage />} />
        <Route path="audit" element={<Guard perm="audit.view"><AuditPage /></Guard>} />
        <Route path="*" element={<Empty>{t("common.pageNotFound")}</Empty>} />
      </Route>
    </Routes>
    </>
  );
}
