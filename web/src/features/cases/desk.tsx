"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord, InboxTab } from "./types";
import { demoCases } from "./demo-cases";
import { Inbox } from "./inbox";
import { CaseDetail } from "./case-detail";

export function Desk({ session }: { session: Session }) {
  const client = useQueryClient();
  const [demo, setDemo] = useState(true);
  const [samples, setSamples] = useState(() => demoCases(session.userId));
  const [selected, setSelected] = useState<string | null>(null);
  const [tab, setTab] = useState<InboxTab>("Act now");
  const [failed, setFailed] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const list = useQuery({
    queryKey: ["cases", session.userId], enabled: !demo, retry: false,
    queryFn: ({ signal }) => api<CaseRecord[]>("/cases", session.token, { signal }),
  });
  const detail = useQuery({
    queryKey: ["case", session.userId, selected], enabled: !demo && !!selected, retry: false,
    queryFn: ({ signal }) => api<CaseRecord>(`/cases/${encodeURIComponent(selected!)}`, session.token, { signal }),
  });
  const cases = demo ? samples : list.data ?? [];
  const item = demo ? samples.find((value) => value.case_id === selected) : detail.data;
  const isFailed = !!selected && (demo ? selected === "DEMO-005" && item?.status === "RECEIVED" : failed.includes(selected));

  const action = useMutation({
    mutationFn: async ({ kind, reason }: { kind: "restore" | "process"; reason?: string }) => {
      if (!selected) return;
      if (demo) {
        setSamples((items) => items.map((value) => value.case_id !== selected ? value : {
          ...value, status: kind === "restore" ? "RECEIVED" : "READY_FOR_REVIEW",
          version: value.version + 1, reasons: [kind === "restore" ? "Restored for review" : "Processing completed"],
        }));
        return;
      }
      try {
        await api(`/cases/${encodeURIComponent(selected)}/${kind}`, session.token, {
          method: "POST", ...(kind === "restore" ? { body: JSON.stringify({ reason }) } : {}),
        });
        setFailed((ids) => ids.filter((id) => id !== selected));
      } catch (error) {
        if (kind === "process" && (!(error instanceof ApiError) || error.status >= 500 && error.status !== 501)) {
          setFailed((ids) => [...ids, selected]);
        }
        throw error;
      }
    },
    onSuccess: async (_, { kind }) => {
      setNotice(`${demo ? "Sample updated" : "Request completed"}: ${kind === "restore" ? "case restored" : "case processed"}.`);
      if (kind === "restore") { setSelected(null); setTab("Act now"); }
      if (!demo) await Promise.all([
        client.invalidateQueries({ queryKey: ["cases", session.userId] }),
        client.invalidateQueries({ queryKey: ["case", session.userId] }),
      ]);
    },
  });

  function open(id: string | null) {
    action.reset();
    setNotice("");
    setSelected(id);
  }

  return (
    <>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-blue-50 p-4">
        <p>{demo ? "Sample data · Changes are temporary and do not affect real cases." : "Live API · Showing cases returned by the backend."}</p>
        <button className="button-secondary" disabled={action.isPending}
          onClick={() => { open(null); setDemo(!demo); setTab("Act now"); }}>
          {demo ? "Use live API" : "Use sample data"}
        </button>
      </div>
      {notice && <p role="status" className="mt-4 text-green-800">{notice}</p>}
      {action.error && <p role="alert" className="mt-4 text-red-700">{action.error.message}</p>}
      {!demo && (selected ? detail.isPending : list.isPending) && <p role="status" className="mt-6">Loading cases…</p>}
      {!demo && (selected ? detail.error : list.error) && <div role="alert" className="panel mt-6">
        <p>{(selected ? detail.error : list.error)?.message}</p>
        <button className="button-secondary mt-3" onClick={() => void (selected ? detail.refetch() : list.refetch())}>Reload</button>
        {selected && <button className="button-secondary ml-2" onClick={() => open(null)}>Back to inbox</button>}
      </div>}
      {selected && item ? <CaseDetail key={`${demo}-${item.case_id}`} item={item} session={session} demo={demo}
        failed={isFailed} pending={action.isPending} onBack={() => open(null)}
        onRestore={(reason) => action.mutate({ kind: "restore", reason })}
        onProcess={() => action.mutate({ kind: "process" })} /> : !selected && (demo || list.isSuccess) &&
        <Inbox cases={cases} tab={tab} onTab={setTab} onOpen={open} />}
    </>
  );
}
