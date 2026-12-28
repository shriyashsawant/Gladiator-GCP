"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord, InboxTab, Review } from "./types";
import { Inbox } from "./inbox";
import { CaseDetail } from "./case-detail";
import { canOpenUploadedCase, needsRetry } from "./case-actions";
import { EmailIntake, type Result } from "./email-intake";

type Action = { kind: "process" } | { kind: "restore"; reason: string }
  | { kind: "review"; review: Review };

export function Desk({ session }: { session: Session }) {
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

  // ---- What is on screen ----

  const view = selected ? detail : list;
  const officer = session.role === "dispute_resolution_officer";
  // 501: the step after reading (classification) is not written yet.
  const notBuilt = action.error instanceof ApiError && action.error.status === 501;

  return (
    <div className="space-y-4">
      {/* Hidden, not removed, so an upload keeps running while a case is open. */}
      <div className={selected ? "hidden" : "flex flex-wrap items-start justify-between gap-3"}>
        <div>
          <h2 className="text-2xl font-semibold">Inbox</h2>
          <p className="text-sm text-slate-600">
            {officer ? "Disputes assigned to you." : "All customer emails."}
          </p>
        </div>
        {!officer && <EmailIntake token={session.token} onDone={submitted} />}
      </div>

      {notice && <p role="status" className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
        {notice}
      </p>}
      {action.error && (notBuilt
        ? <p role="status" className="rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">
            Sorting emails by type is not built yet. The text read so far is saved, with private numbers hidden.
          </p>
        : <p role="alert" className="rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800">{action.error.message}</p>)}

      {view.isPending && <p role="status" className="text-sm text-slate-500">Loading…</p>}
      {view.error && <div role="alert" className="panel">
        <p>{view.error.message}</p>
        <button className="button-secondary mt-3" onClick={() => void view.refetch()}>Reload</button>
        {selected && <button className="button-secondary ml-2" onClick={() => open(null)}>Back to inbox</button>}
      </div>}

      {!selected && list.data && <Inbox cases={list.data} officer={officer} tab={tab} onTab={setTab} onOpen={open} />}
      {selected && detail.data && <CaseDetail
        key={selected}
        item={detail.data}
        session={session}
        failed={needsRetry(detail.data)}
        pending={action.isPending}
        onBack={() => open(null)}
        onProcess={() => action.mutate({ kind: "process" })}
        onRestore={(reason) => action.mutate({ kind: "restore", reason })}
        onReview={(review) => action.mutate({ kind: "review", review })}
      />}
    </div>
  );
}
