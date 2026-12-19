import { useCallback, useEffect, useRef, useState } from "react";
import type { QAMessage } from "../types";

export interface StreamState {
  isStreaming: boolean;
  streamingText: string;
  retrievedEventIds: string[];
  thinEvidence: boolean;
  error: string | null;
}

type SSEEvent =
  | { type: "retrieval"; event_ids: string[]; thin_evidence: boolean }
  | { type: "token"; text: string }
  | { type: "done"; message: QAMessage }
  | { type: "error"; detail: string };

export function useQAStream(
  workspaceId: string,
  onMessageCommitted: (userMsg: QAMessage, assistantMsg: QAMessage) => void,
) {
  const [state, setState] = useState<StreamState>({
    isStreaming: false,
    streamingText: "",
    retrievedEventIds: [],
    thinEvidence: false,
    error: null,
  });

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, [workspaceId]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setState((prev) => ({ ...prev, isStreaming: false }));
  }, []);

  const ask = useCallback(
    async (question: string) => {
      const trimmed = question.trim();
      if (!trimmed) return;

      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      const optimisticUser: QAMessage = {
        id: `temp-user-${Date.now()}`,
        workspace_id: workspaceId,
        role: "user",
        content: trimmed,
        cited_event_ids: [],
        thin_evidence: false,
        created_at: new Date().toISOString(),
      };

      setState({
        isStreaming: true,
        streamingText: "",
        retrievedEventIds: [],
        thinEvidence: false,
        error: null,
      });

      let accumulated = "";
      let retrievedIds: string[] = [];
      let isThin = false;
      let committed = false;

      try {
        const res = await fetch(
          `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/qa/stream`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
            credentials: "include",
            body: JSON.stringify({ question: trimmed }),
            signal: controller.signal,
          },
        );

        if (!res.ok) {
          let detail = `Streaming request failed (${res.status})`;
          try {
            const data = (await res.json()) as { detail?: string };
            if (data.detail) detail = data.detail;
          } catch {
            // ignore
          }
          setState({
            isStreaming: false,
            streamingText: "",
            retrievedEventIds: [],
            thinEvidence: false,
            error: detail,
          });
          return;
        }

        const reader = res.body?.getReader();
        if (!reader) {
          throw new Error("Response stream unavailable.");
        }

        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split(/\r?\n\r?\n/);
          buffer = frames.pop() ?? "";

          for (const frame of frames) {
            const lines = frame.split(/\r?\n/);
            for (const line of lines) {
              if (!line.startsWith("data:")) continue;
              const raw = line.slice(5).trim();
              if (!raw || raw === "[DONE]") continue;

              let event: SSEEvent;
              try {
                event = JSON.parse(raw) as SSEEvent;
              } catch {
                continue;
              }

              if (event.type === "retrieval") {
                retrievedIds = event.event_ids ?? [];
                isThin = Boolean(event.thin_evidence);
                setState((prev) => ({
                  ...prev,
                  retrievedEventIds: retrievedIds,
                  thinEvidence: isThin,
                }));
              } else if (event.type === "token") {
                accumulated += event.text ?? "";
                setState((prev) => ({
                  ...prev,
                  streamingText: accumulated,
                }));
              } else if (event.type === "done") {
                committed = true;
                onMessageCommitted(optimisticUser, event.message);
                setState({
                  isStreaming: false,
                  streamingText: "",
                  retrievedEventIds: [],
                  thinEvidence: false,
                  error: null,
                });
              } else if (event.type === "error") {
                setState({
                  isStreaming: false,
                  streamingText: "",
                  retrievedEventIds: retrievedIds,
                  thinEvidence: isThin,
                  error: event.detail || "Q&A stream encountered an error.",
                });
                return;
              }
            }
          }
        }

        if (!committed && accumulated.trim()) {
          const fallbackAssistant: QAMessage = {
            id: `temp-assistant-${Date.now()}`,
            workspace_id: workspaceId,
            role: "assistant",
            content: accumulated,
            cited_event_ids: retrievedIds,
            thin_evidence: isThin,
            created_at: new Date().toISOString(),
          };
          onMessageCommitted(optimisticUser, fallbackAssistant);
          setState({
            isStreaming: false,
            streamingText: "",
            retrievedEventIds: [],
            thinEvidence: false,
            error: null,
          });
        } else if (!committed) {
          setState((prev) => ({ ...prev, isStreaming: false }));
        }
      } catch (err) {
        if ((err as DOMException)?.name === "AbortError") {
          setState((prev) => ({ ...prev, isStreaming: false }));
          return;
        }
        setState({
          isStreaming: false,
          streamingText: "",
          retrievedEventIds: retrievedIds,
          thinEvidence: isThin,
          error: err instanceof Error ? err.message : "Unable to reach Q&A stream.",
        });
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null;
        }
      }
    },
    [workspaceId, onMessageCommitted],
  );

  return { ...state, ask, cancel };
}
