import { useQueryClient } from "@tanstack/react-query";
import { App as AntApp, Button } from "antd";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";

import { noticeFor, staleKeys } from "../lib/liveEvents";
import { followChanges } from "../lib/liveFeed";
import { refresh } from "../lib/refresh";

/**
 * Keeps every open page current: the server says what changed, and only what that touches is loaded again.
 * The browser reconnects by itself and resumes after the last change it saw, so nothing is missed.
 */
export function LiveUpdates({ userId }: { userId: string }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { notification } = AntApp.useApp();
  // The router hands out a new function on every page, and moving around must not drop the connection.
  const go = useRef(navigate);
  useEffect(() => {
    go.current = navigate;
  }, [navigate]);

  useEffect(() => {
    return followChanges(userId, (event) => {
      for (const key of staleKeys(event.kind)) refresh(queryClient, key);
      const notice = noticeFor(event);
      if (!notice) return;
      const key = `event-${event.id}`;
      notification[notice.type]({
        key,
        message: notice.title,
        description: notice.text,
        duration: notice.type === "success" ? 5 : 0, // a problem stays until you've seen it
        btn: notice.to ? (
          <Button
            size="small"
            onClick={() => {
              notification.destroy(key);
              go.current(notice.to!);
            }}
          >
            Open
          </Button>
        ) : undefined,
      });
    });
  }, [userId, queryClient, notification]);

  return null;
}
