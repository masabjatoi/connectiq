import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Result, Spin } from "antd";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { ApiError, api } from "./api/client";
import { AppShell } from "./app/AppShell";
import { AuthPage } from "./features/auth/AuthPage";
import { AnalyticsPage } from "./features/career/AnalyticsPage";
import { ContentPage } from "./features/content/ContentPage";
import { CareerPage } from "./features/career/CareerPage";
import { OpportunitiesPage } from "./features/career/OpportunitiesPage";
import { SavedPostsPage } from "./features/career/SavedPostsPage";
import { CompaniesPage, CompanyDetailPage } from "./features/companies/CompaniesPage";
import { ContactDetailPage } from "./features/contacts/ContactDetailPage";
import { ContactsPage } from "./features/contacts/ContactsPage";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { FollowUpsPage } from "./features/outreach/FollowUpsPage";
import { OutreachPage } from "./features/outreach/OutreachPage";
import { PrioritiesPage } from "./features/priorities/PrioritiesPage";
import { ActivityPage } from "./features/activity/ActivityPage";
import { SearchPage } from "./features/activity/SearchPage";
import { WorkPage } from "./features/activity/WorkPage";
import { SettingsPage } from "./features/settings/SettingsPage";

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
          <Route path="priorities" element={<PrioritiesPage />} />
          <Route path="outreach" element={<OutreachPage />} />
          <Route path="follow-ups" element={<FollowUpsPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="work" element={<WorkPage />} />
          <Route path="activity" element={<ActivityPage />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="opportunities" element={<OpportunitiesPage />} />
          <Route path="saved-posts" element={<SavedPostsPage />} />
          <Route path="career" element={<CareerPage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="content" element={<ContentPage />} />
          <Route path="*" element={<Result status="404" title="Page not found" extra={<Link to="/">Go to the dashboard</Link>} />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
