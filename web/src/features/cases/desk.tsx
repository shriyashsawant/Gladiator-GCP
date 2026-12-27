"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord, InboxTab } from "./types";
import { Inbox } from "./inbox";
import { CaseDetail } from "./case-detail";

type Action = { kind: "process" } | { kind: "restore"; reason: string };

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

  // ---- Changing: process or restore the open case ----

  const action = useMutation({
    mutationFn: (request: Action) =>
      api(`/cases/${selected}/${request.kind}`, session.token, {
        method: "POST",
        body: request.kind === "restore" ? JSON.stringify({ reason: request.reason }) : undefined,
      }),
    onSuccess: (_, request) => {
      if (request.kind === "restore") {
        setSelected(null);
        setTab("Act now");
      }
      return client.invalidateQueries({ queryKey: ["cases"] });
    },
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
        {action.variables.kind === "restore" ? "Case restored." : "Case processed."}
      </p>}
      {action.error && <p role="alert" className="mt-4 text-red-700">{action.error.message}</p>}

      {view.isPending && <p role="status" className="mt-6">Loading…</p>}
      {view.error && <div role="alert" className="panel mt-6">
        <p>{view.error.message}</p>
        <button className="button-secondary mt-3" onClick={() => void view.refetch()}>Reload</button>
        {selected && <button className="button-secondary ml-2" onClick={() => open(null)}>Back to inbox</button>}
      </div>}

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
