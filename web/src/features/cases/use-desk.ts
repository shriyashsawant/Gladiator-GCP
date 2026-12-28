// The inbox's data and actions: what is loaded, what is open, and what a button does.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord, InboxTab, Review } from "./types";
import { canOpenUploadedCase } from "./case-actions";
import type { Result } from "./email-intake";

type Action = { kind: "process" } | { kind: "restore"; reason: string }
  | { kind: "review"; review: Review };

export function useDesk(session: Session) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<InboxTab>("Act now");
  const [notice, setNotice] = useState("");

  // ---- Reading: the inbox, and the case that is open ----

  const list = useQuery({
    queryKey: ["cases", session.userId],
    queryFn: ({ signal }) => api<CaseRecord[]>("/cases", session.token, { signal }),
    retry: false,
  });
  const detail = useQuery({
    queryKey: ["cases", session.userId, selected],
    queryFn: ({ signal }) => api<CaseRecord>(`/cases/${encodeURIComponent(selected!)}`, session.token, { signal }),
    enabled: !!selected,
    retry: false,
  });

  // ---- Changing: process, restore or decide the open case ----

  const action = useMutation({
    onMutate: () => setNotice(""),
    mutationFn: (request: Action) => {
      if (request.kind === "review") {
        const review = { ...request.review, expected_version: detail.data!.version };
        return api<CaseRecord>(`/cases/${selected}/reviews`, session.token, { method: "POST", body: JSON.stringify(review) });
      }
      return api<CaseRecord>(`/cases/${selected}/${request.kind}`, session.token, {
        method: "POST",
        body: request.kind === "restore" ? JSON.stringify({ reason: request.reason }) : undefined,
      });
    },
    onSuccess: (result, request) => {
      if (request.kind === "process") setNotice("Case processed.");
      if (request.kind === "review") {
        setNotice(request.review.decision === "escalate" ? "Sent to the dispute officer." : "Decision saved.");
      }
      if (request.kind === "restore") {
        setNotice("Case restored.");
        setSelected(null);
        setTab("Act now");
      }
    },
    // Read again even after an error: a failed run still saves the text it has read.
    onSettled: () => client.invalidateQueries({ queryKey: ["cases", session.userId] }),
  });

  function submitted(results: Result[], stay = false) {
    setNotice(""); // never leave an old success message beside a new error
    const saved = results.flatMap((result) => result.case ?? []);
    if (results.length === 1 && saved.length && !stay) {
      const canOpen = canOpenUploadedCase(saved[0], session);
      if (canOpen) setSelected(saved[0].case_id);
      setNotice(canOpen ? "Email submitted." : "Email submitted. It will appear in your inbox when assigned to you.");
    } else if (saved.length) {
      setNotice(`${saved.length} of ${results.length} emails submitted.`);
    }
    void client.invalidateQueries({ queryKey: ["cases", session.userId] });
  }

  function open(id: string | null) {
    action.reset();
    setNotice("");
    setSelected(id);
  }

  return { list, detail, action, selected, tab, setTab, notice, open, submitted };
}
