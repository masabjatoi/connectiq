import { LinkOutlined, SearchOutlined, SendOutlined } from "@ant-design/icons";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Empty, Input, List, Space, Spin, Tag, Typography } from "antd";
import { useEffect, useRef, useState } from "react";

import { ApiError, api } from "../../api/client";
import type { ChatPerson, ChatStep, Job } from "../../api/types";
import { ResearchDrawer } from "./ResearchDrawer";

interface Message {
  role: "user" | "assistant";
  content: string;
  steps?: ChatStep[];
  people?: ChatPerson[];
  failed?: boolean;
}

const STARTERS = [
  "How many founders do I have, and at which companies?",
  "Which companies have the most HR and recruitment people?",
  "Who are the senior people in technology I connected with in 2025?",
];
const HISTORY = 18; // earlier messages sent with each question (the server accepts 20 including the new one)

function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong.";
}

/** Plain text only: the model's words are never rendered as HTML. */
function Text({ children }: { children: string }) {
  return <div style={{ whiteSpace: "pre-wrap", lineHeight: 1.6 }}>{children}</div>;
}

export function ChatTab({ job }: { job: Job }) {
  const status = useQuery({ queryKey: ["assist-status"], queryFn: api.assistStatus, staleTime: 60_000 });
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [researching, setResearching] = useState<ChatPerson | null>(null);
  const bottom = useRef<HTMLDivElement>(null);

  const ask = useMutation({
    mutationFn: (history: Message[]) =>
      api.chat(
        job.id,
        history
          .filter((m) => !m.failed)
          .slice(-HISTORY - 1)
          .map((m) => ({ role: m.role, content: m.content.slice(0, 2000) })),
      ),
    onSuccess: (r) => setMessages((m) => [...m, { role: "assistant", content: r.reply, steps: r.steps, people: r.people }]),
    onError: (e) => setMessages((m) => [...m, { role: "assistant", content: errorText(e), failed: true }]),
  });

  // A block body on purpose: newer browsers return a Promise from scrollIntoView, and React would treat a
  // returned value as a cleanup function and crash calling it.
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  }, [messages.length, ask.isPending]);

  const send = (text: string) => {
    const question = text.trim();
    if (!question || ask.isPending) return;
    const next: Message[] = [...messages, { role: "user", content: question }];
    setMessages(next);
    setDraft("");
    ask.mutate(next);
  };
  const openResearch = (p: ChatPerson) => setResearching(p);

  if (status.isPending) return <Spin />;
  if (status.isError) return <Alert type="error" showIcon message={errorText(status.error)} />;
  if (!status.data.chat) {
    return (
      <Alert
        type="info"
        showIcon
        message="The assistant is off"
        description={
          <>
            <p>
              Ask questions about these results in plain words, and research a person on the web. To turn it on, add to the{" "}
              <code>.env</code> file next to <code>docker-compose.yml</code>, then run <code>docker compose up -d</code>:
            </p>
            <pre style={{ margin: 0 }}>{"ASSIST_PROVIDER=groq\nGROQ_API_KEY=<your key from console.groq.com>\nTAVILY_API_KEY=<optional, for Research>"}</pre>
            <p style={{ marginTop: 8, marginBottom: 0 }}>
              Or <code>ASSIST_PROVIDER=ollama</code> to keep everything on this computer. Details are in <code>.env.example</code>.
            </p>
          </>
        }
      />
    );
  }

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
        Answers come only from the results of this file, through the same searches as the Connections tab; each answer shows the
        lookups it made. Using {status.data.provider} ({status.data.model}). Matching people's names, titles and companies are sent to
        it; emails never are. Nothing is saved: the conversation disappears when you leave the page.
      </Typography.Paragraph>

      <Card size="small" styles={{ body: { maxHeight: 560, overflowY: "auto" } }}>
        {messages.length === 0 && !ask.isPending ? (
          <Empty description="Ask about your connections" image={Empty.PRESENTED_IMAGE_SIMPLE}>
            <Space wrap style={{ justifyContent: "center" }}>
              {STARTERS.map((s) => (
                <Button key={s} size="small" onClick={() => send(s)}>
                  {s}
                </Button>
              ))}
            </Space>
          </Empty>
        ) : (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            {messages.map((m, i) => (
              <ChatBubble key={i} message={m} canResearch={status.data.research} onResearch={openResearch} />
            ))}
            {ask.isPending && (
              <Space>
                <Spin size="small" /> <Typography.Text type="secondary">Looking through your results...</Typography.Text>
              </Space>
            )}
            <div ref={bottom} />
          </Space>
        )}
      </Card>

      <Space.Compact style={{ width: "100%" }}>
        <Input.TextArea
          value={draft}
          maxLength={2000}
          autoSize={{ minRows: 1, maxRows: 4 }}
          placeholder="Ask about your connections, e.g. Which founders work in fintech?"
          onChange={(e) => setDraft(e.target.value)}
          onPressEnter={(e) => {
            if (!e.shiftKey) {
              e.preventDefault();
              send(draft);
            }
          }}
          aria-label="Your question"
        />
        <Button type="primary" icon={<SendOutlined />} loading={ask.isPending} onClick={() => send(draft)} aria-label="Send">
          Send
        </Button>
      </Space.Compact>
      {messages.length > 0 && (
        <Button size="small" onClick={() => setMessages([])} disabled={ask.isPending}>
          Clear conversation
        </Button>
      )}

      <ResearchDrawer jobId={job.id} target={researching} onClose={() => setResearching(null)} />
    </Space>
  );
}

function ChatBubble({ message, canResearch, onResearch }: { message: Message; canResearch: boolean; onResearch: (p: ChatPerson) => void }) {
  const mine = message.role === "user";
  return (
    <div style={{ display: "flex", justifyContent: mine ? "flex-end" : "flex-start" }}>
      <div
        style={{
          maxWidth: mine ? "80%" : "100%",
          width: mine ? undefined : "100%",
          padding: "8px 12px",
          borderRadius: 8,
          background: mine ? "#eef5ff" : message.failed ? "#fff2f0" : "#fafafa",
          border: "1px solid #f0f0f0",
        }}
      >
        <Text>{message.content}</Text>
        {!!message.steps?.length && (
          <div style={{ marginTop: 8 }}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              Lookups:{" "}
            </Typography.Text>
            {message.steps.map((s, i) => (
              <Tag key={i} style={{ marginBottom: 4 }}>
                {s.summary}
              </Tag>
            ))}
          </div>
        )}
        {!!message.people?.length && (
          <List
            size="small"
            style={{ marginTop: 8, background: "#fff" }}
            bordered
            dataSource={message.people}
            renderItem={(p) => (
              <List.Item
                actions={
                  canResearch && p.name
                    ? [
                        <Button key="r" size="small" icon={<SearchOutlined />} onClick={() => onResearch(p)}>
                          Research
                        </Button>,
                      ]
                    : []
                }
              >
                <List.Item.Meta
                  title={
                    <Space size={4} wrap>
                      <span>{p.name ?? "No name"}</span>
                      {p.profile_url && (
                        <a href={p.profile_url} target="_blank" rel="noopener noreferrer" aria-label={`LinkedIn profile of ${p.name ?? "this person"}`}>
                          <LinkOutlined />
                        </a>
                      )}
                    </Space>
                  }
                  description={
                    <>
                      <div>{[p.position, p.company].filter(Boolean).join(" at ") || "No position"}</div>
                      <Space size={[0, 4]} wrap style={{ marginTop: 4 }}>
                        {p.categories.map((c) => (
                          <Tag key={c}>{c}</Tag>
                        ))}
                        <Tag color="default">{p.seniority}</Tag>
                      </Space>
                    </>
                  }
                />
              </List.Item>
            )}
          />
        )}
      </div>
    </div>
  );
}
