import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, Layout, Result, Space, Spin, Typography } from "antd";

import { ApiError, api } from "./api/client";
import { AuthPage } from "./features/auth/AuthPage";
import { WorkspacePage } from "./features/workspace/WorkspacePage";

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
    <Layout style={{ minHeight: "100vh" }}>
      <Layout.Header style={{ background: "#fff", borderBottom: "1px solid #eee", display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 24px" }}>
        <Typography.Title level={4} style={{ margin: 0 }}>
          ConnectIQ
        </Typography.Title>
        <Space>
          <Typography.Text type="secondary">{me.data.email}</Typography.Text>
          <Button onClick={() => logout.mutate()} loading={logout.isPending}>
            Sign out
          </Button>
        </Space>
      </Layout.Header>
      <Layout.Content style={{ padding: 24, maxWidth: 1280, width: "100%", margin: "0 auto" }}>
        <WorkspacePage />
      </Layout.Content>
    </Layout>
  );
}
