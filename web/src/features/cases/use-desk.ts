// The inbox's data and actions: what is loaded, what is open, and what a button does.
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import { tabKeys, type CasePage, type CaseRecord, type InboxSort, type InboxTab, type Review } from "./types";
import { canOpenUploadedCase } from "./case-actions";
import type { Result } from "./email-intake";

type Action = { kind: "process" } | { kind: "restore"; reason: string }
  | { kind: "review"; review: Review };

export function useDesk(session: Session) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<InboxTab>("Act now");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<InboxSort>("act_by");
  const [notice, setNotice] = useState("");

  // ---- Reading: one page of the inbox, and the case that is open ----
  // The open case stays cached until something is changed here (lib/query-client.ts). The list is
  // read again on every tab or page change, so all the tabs show counts from the same moment.

  const list = useQuery({
    queryKey: ["cases", session.userId, "list", tab, page, sort],
    queryFn: ({ signal }) => api<CasePage>(`/cases?tab=${tabKeys[tab]}&page=${page}&sort=${sort}`, session.token, { signal }),
    enabled: !selected, // not while a case is open: it reloads once on the way back
    placeholderData: keepPreviousData, // the old page stays up while the next one loads
    staleTime: 0,
    gcTime: 0, // an old tab's counts are never shown again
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
        window.scrollTo({ top: 0 }); // the message is at the top
        const sent = { escalate: "Sent to the dispute officer.", send_back: "Sent back to the support agent." };
        setNotice(request.review.decision === "escalate" ? sent.escalate
          : request.review.decision === "send_back" ? sent.send_back : "Decision saved.");
        if (request.review.decision === "send_back") setSelected(null); // no longer the officer's
      }
      if (request.kind === "restore") {
        setNotice("Case restored.");
        setSelected(null);
        showTab("Act now");
      }
    },
    // Read again even after an error: a failed run still saves the text it has read.
    onSettled: (result, error, request) => {
      // A review answers with the updated case, so it is not read a second time.
      const reviewed = request.kind === "review" && !error && result;
      if (reviewed) client.setQueryData(["cases", session.userId, selected], result);
      return client.invalidateQueries({
        queryKey: ["cases", session.userId],
        predicate: (query) => !(reviewed && query.queryKey.length === 3 && query.queryKey[2] === selected),
      });
    },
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

  function showTab(name: InboxTab) {
    setTab(name);
    setPage(1);
  }

  function sortBy(order: InboxSort) {
    setSort(order);
    setPage(1);
  }

  const reload = () => void client.invalidateQueries({ queryKey: ["cases", session.userId] });

  function processed(message: string) {
    setNotice(message);
    reload();
  }

  return {
    list, detail, action, selected, tab, showTab, sort, sortBy, setPage, reload, notice, open, submitted,
    processed,
  };
}
