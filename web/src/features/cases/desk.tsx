"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord, InboxTab } from "./types";
import { Inbox } from "./inbox";
import { CaseDetail } from "./case-detail";
import { canOpenUploadedCase, needsRetry } from "./case-actions";
import { EmailIntake } from "./email-intake";
import { submitEmails, type EmailInput } from "./email-submission";

type Action = { kind: "process" } | { kind: "restore"; reason: string };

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

  const refreshCases = () => client.invalidateQueries({ queryKey: ["cases", session.userId] });

  const intake = useMutation({
    onMutate: () => setNotice(""),
    mutationFn: (emails: EmailInput[]) => submitEmails(emails, session.token),
    onSuccess: (results) => {
      const saved = results.flatMap((result) => "case" in result ? [result.case] : []);
      if (!saved.length) return;
      if (results.length === 1) {
        const canOpen = canOpenUploadedCase(saved[0], session);
        if (canOpen) setSelected(saved[0].case_id);
        setNotice(canOpen ? "Email submitted." : "Email submitted. It will appear in your inbox when assigned to you.");
      } else {
        const count = saved.length === results.length ? saved.length : `${saved.length} of ${results.length}`;
        setNotice(`${count} emails submitted.`);
      }
    },
    onSettled: refreshCases,
  });

  const action = useMutation({
    onMutate: () => setNotice(""),
    mutationFn: (request: Action) => api<CaseRecord>(`/cases/${selected}/${request.kind}`, session.token, {
      method: "POST",
      body: request.kind === "restore" ? JSON.stringify({ reason: request.reason }) : undefined,
    }),
    onSuccess: (_, request) => {
      if (request.kind === "process") setNotice("Case processed.");
      if (request.kind === "restore") {
        setNotice("Case restored.");
        setSelected(null);
        setTab("Act now");
      }
    },
    // Read again even after an error: a failed run still saves the text it has read.
    onSettled: refreshCases,
  });

  function open(id: string | null) {
    action.reset();
    intake.reset();
    setNotice("");
    setSelected(id);
  }

  // ---- What is on screen ----

  const view = selected ? detail : list;
  const rejected = intake.data?.filter((result) => "error" in result) ?? [];
  // 501: the step after reading (classification) is not written yet.
  const notBuilt = action.error instanceof ApiError && action.error.status === 501;

  return (
    <div className="space-y-4">
      <div hidden={!!selected} className="space-y-4">
        <div>
          <h2 className="text-2xl font-semibold">Inbox</h2>
          <p className="text-sm text-slate-600">Customer emails, nearest deadline first.</p>
        </div>
        <EmailIntake pending={intake.isPending} submit={intake.mutateAsync} />
      </div>

      {notice && <p role="status" className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
        {notice}
      </p>}
      {!!rejected.length && <div role="alert" className="rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800">
        <p className="font-semibold">Could not submit</p>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          {rejected.map((result, index) => (
            <li key={index} className="break-words"><strong>{result.label}</strong> {result.error}</li>
          ))}
        </ul>
      </div>}
      {action.error && (notBuilt
        ? <p role="status" className="rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">
            {action.error.message} The text read so far is saved, with private numbers hidden.
          </p>
        : <p role="alert" className="rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800">{action.error.message}</p>)}

      {view.isPending && <p role="status" className="text-sm text-slate-500">Loading…</p>}
      {view.error && <div role="alert" className="panel">
        <p>{view.error.message}</p>
        <button className="button-secondary mt-3" onClick={() => void view.refetch()}>Reload</button>
        {selected && <button className="button-secondary ml-2" onClick={() => open(null)}>Back to inbox</button>}
      </div>}

      {!selected && list.data && <fieldset disabled={intake.isPending}>
        <Inbox cases={list.data} tab={tab} onTab={setTab} onOpen={open} />
      </fieldset>}
      {selected && detail.data && <CaseDetail
        key={selected}
        item={detail.data}
        session={session}
        failed={needsRetry(detail.data)}
        pending={action.isPending || intake.isPending}
        onBack={() => open(null)}
        onProcess={() => action.mutate({ kind: "process" })}
        onRestore={(reason) => action.mutate({ kind: "restore", reason })}
      />}
    </div>
  );
}
