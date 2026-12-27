"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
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

  return (
    <>
      {action.isSuccess && <p role="status" className="mt-4 text-green-800">
        {{ upload: "Email uploaded.", process: "Case processed.", restore: "Case restored." }[action.variables.kind]}
      </p>}
      {action.error && <p role="alert" className="mt-4 text-red-700">{action.error.message}</p>}

      {view.isPending && <p role="status" className="mt-6">Loading…</p>}
      {view.error && <div role="alert" className="panel mt-6">
        <p>{view.error.message}</p>
        <button className="button-secondary mt-3" onClick={() => void view.refetch()}>Reload</button>
        {selected && <button className="button-secondary ml-2" onClick={() => open(null)}>Back to inbox</button>}
      </div>}

      {!selected && list.data && <label className="button-primary mt-6 inline-block cursor-pointer">
        {action.isPending ? "Uploading…" : "Upload email (.eml)"}
        <input type="file" accept=".eml" className="sr-only" disabled={action.isPending}
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = ""; // so the same file can be chosen again
            if (file) action.mutate({ kind: "upload", file });
          }} />
      </label>}
      {!selected && list.data && <Inbox cases={list.data} tab={tab} onTab={setTab} onOpen={open} />}
      {selected && detail.data && <CaseDetail
        key={selected}
        item={detail.data}
        session={session}
        failed={action.isError && action.variables.kind === "process"}
        pending={action.isPending}
        onBack={() => open(null)}
        onProcess={() => action.mutate({ kind: "process" })}
        onRestore={(reason) => action.mutate({ kind: "restore", reason })}
      />}
    </>
  );
}
