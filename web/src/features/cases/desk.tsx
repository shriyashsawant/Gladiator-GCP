"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord, InboxTab } from "./types";
import { Inbox } from "./inbox";
import { CaseDetail } from "./case-detail";

type Action = { kind: "upload"; file: File } | { kind: "process" } | { kind: "restore"; reason: string };

export function Desk({ session }: { session: Session }) {
  const client = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<InboxTab>("Act now");

  // ---- Reading: the inbox, and the case that is open ----

  const list = useQuery({
    queryKey: ["cases"],
    queryFn: () => api<CaseRecord[]>("/cases", session.token),
    retry: false,
  });
  const detail = useQuery({
    queryKey: ["cases", selected],
    queryFn: () => api<CaseRecord>(`/cases/${selected}`, session.token),
    enabled: !!selected,
    retry: false,
  });

  // ---- Changing: upload an email, or process or restore the open case ----

  const action = useMutation({
    mutationFn: (request: Action) => {
      if (request.kind === "upload") {
        const form = new FormData();
        form.append("file", request.file);
        return api<CaseRecord>("/cases/eml", session.token, { method: "POST", body: form });
      }
      return api<CaseRecord>(`/cases/${selected}/${request.kind}`, session.token, {
        method: "POST",
        body: request.kind === "restore" ? JSON.stringify({ reason: request.reason }) : undefined,
      });
    },
    onSuccess: (result, request) => {
      if (request.kind === "upload") setSelected(result.case_id);
      if (request.kind === "restore") {
        setSelected(null);
        setTab("Act now");
      }
    },
    // Read again even after an error: a failed run still saves the text it has read.
    onSettled: () => client.invalidateQueries({ queryKey: ["cases"] }),
  });

  function open(id: string | null) {
    action.reset();
    setSelected(id);
  }

  // ---- What is on screen ----

  const view = selected ? detail : list;
  // 501: the step after reading (classification) is not written yet.
  const notBuilt = action.error instanceof ApiError && action.error.status === 501;

  return (
    <div className="space-y-4">
      {!selected && <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">Inbox</h2>
          <p className="text-sm text-slate-600">Customer emails, nearest deadline first.</p>
        </div>
        <label className="button-primary cursor-pointer">
          {action.isPending ? "Uploading…" : "Upload email (.eml)"}
          <input type="file" accept=".eml" className="sr-only" disabled={action.isPending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = ""; // so the same file can be chosen again
              if (file) action.mutate({ kind: "upload", file });
            }} />
        </label>
      </div>}

      {action.isSuccess && <p role="status" className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
        {{ upload: "Email uploaded.", process: "Case processed.", restore: "Case restored." }[action.variables.kind]}
      </p>}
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

      {!selected && list.data && <Inbox cases={list.data} tab={tab} onTab={setTab} onOpen={open} />}
      {selected && detail.data && <CaseDetail
        key={selected}
        item={detail.data}
        session={session}
        failed={action.isError && action.variables.kind === "process" && !notBuilt}
        pending={action.isPending}
        onBack={() => open(null)}
        onProcess={() => action.mutate({ kind: "process" })}
        onRestore={(reason) => action.mutate({ kind: "restore", reason })}
      />}
    </div>
  );
}
