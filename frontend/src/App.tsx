import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Result, Spin } from "antd";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";

import { ApiError, api } from "./api/client";
import { AppShell } from "./app/AppShell";
import { ConversationsPage, InsightsPage, MovedTo, OpportunitiesHub, TodayPage } from "./app/hubs";
import { AuthPage } from "./features/auth/AuthPage";
import { ContentPage } from "./features/content/ContentPage";
import { SavedPostsPage } from "./features/career/SavedPostsPage";
import { CompaniesPage, CompanyDetailPage } from "./features/companies/CompaniesPage";
import { ContactDetailPage } from "./features/contacts/ContactDetailPage";
import { ContactsPage } from "./features/contacts/ContactsPage";
import { PrioritiesPage } from "./features/priorities/PrioritiesPage";
import { IntegrationsPage } from "./features/integrations/IntegrationsPage";
import { SearchPage } from "./features/activity/SearchPage";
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
        <Route element={<AppShell userId={me.data.id} email={me.data.email} onSignOut={() => logout.mutate()} signingOut={logout.isPending} />}>
          <Route index element={<TodayPage />} />
          <Route path="connections" element={<ContactsPage />} />
          <Route path="connections/:id" element={<ContactDetailPage />} />
          <Route path="companies" element={<CompaniesPage />} />
          <Route path="companies/:id" element={<CompanyDetailPage />} />
          <Route path="priorities" element={<PrioritiesPage />} />
          <Route path="outreach" element={<ConversationsPage />} />
          <Route path="follow-ups" element={<Navigate to="/outreach?show=theirs" replace />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="integrations" element={<IntegrationsPage />} />
          <Route path="work" element={<MovedTo to="/" tab="tasks" />} />
          <Route path="activity" element={<MovedTo to="/analytics" tab="history" />} />
          <Route path="search" element={<SearchPage />} />
          <Route path="opportunities" element={<OpportunitiesHub />} />
          <Route path="saved-posts" element={<SavedPostsPage />} />
          <Route path="career" element={<MovedTo to="/opportunities" tab="resumes" />} />
          <Route path="analytics" element={<InsightsPage />} />
          <Route path="content" element={<ContentPage />} />
          <Route path="*" element={<Result status="404" title="Page not found" extra={<Link to="/">Go to Today</Link>} />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}
