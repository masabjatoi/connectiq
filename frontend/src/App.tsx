import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Result, Spin } from "antd";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { ApiError, api } from "./api/client";
import { AppShell } from "./app/AppShell";
import { AuthPage } from "./features/auth/AuthPage";
import { CompaniesPage, CompanyDetailPage } from "./features/companies/CompaniesPage";
import { ContactDetailPage } from "./features/contacts/ContactDetailPage";
import { ContactsPage } from "./features/contacts/ContactsPage";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { ComingLater } from "./features/placeholder/ComingLater";
import { SettingsPage } from "./features/settings/SettingsPage";

const LATER: { path: string; title: string; phase: string; what: string }[] = [
  { path: "priorities", title: "Daily Priorities", phase: "Phase 8", what: "Choose today's goal and get a ranked, explained list of people for it." },
  { path: "opportunities", title: "Opportunities", phase: "Phase 10", what: "Jobs, contracts, referrals and collaborations, linked to people and companies." },
  { path: "outreach", title: "Outreach CRM", phase: "Phase 9", what: "Every conversation per person, with drafts you approve. ConnectIQ never sends anything itself." },
  { path: "follow-ups", title: "Follow-ups", phase: "Phase 9", what: "Due, upcoming and overdue follow-ups. Until then, follow-up dates you save show on the dashboard." },
  { path: "saved-posts", title: "Saved Posts", phase: "Phase 10", what: "Your saved LinkedIn posts and research notes, linked to people and companies." },
  { path: "career", title: "Career & Resume", phase: "Phase 10", what: "Your resume versions and the opportunities each was used for." },
  { path: "analytics", title: "Analytics", phase: "Phase 10", what: "Response rates, outcomes and recommendation quality over time." },
];

export function App() {
  const queryClient = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api.me();
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
  });
  const logout = useMutation({
    mutationFn: api.logout,
    onSettled: () => {
      queryClient.clear();
      queryClient.setQueryData(["me"], null);
    },
  });

  if (me.isPending) {
    return <Spin fullscreen tip="Loading" />;
  }
  if (me.isError) {
    return (
      <Result
        status="warning"
        title="ConnectIQ can't reach its server"
        subTitle={me.error instanceof Error ? me.error.message : undefined}
        extra={<Button onClick={() => me.refetch()}>Try again</Button>}
      />
    );
  }
  if (!me.data) {
    return <AuthPage onSignedIn={(user) => queryClient.setQueryData(["me"], user)} />;
  }
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppShell email={me.data.email} onSignOut={() => logout.mutate()} signingOut={logout.isPending} />}>
          <Route index element={<DashboardPage />} />
          <Route path="connections" element={<ContactsPage />} />
          <Route path="connections/:id" element={<ContactDetailPage />} />
          <Route path="companies" element={<CompaniesPage />} />
          <Route path="companies/:id" element={<CompanyDetailPage />} />
          <Route path="settings" element={<SettingsPage />} />
          {LATER.map((p) => (
            <Route key={p.path} path={p.path} element={<ComingLater title={p.title} phase={p.phase} what={p.what} />} />
          ))}
          <Route path="*" element={<Result status="404" title="Page not found" extra={<Link to="/">Go to the dashboard</Link>} />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
