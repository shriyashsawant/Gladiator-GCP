// Find a case by the end of its order number or case ID.
"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import { StatusBadge } from "./status-badge";
import type { CaseRecord } from "./types";

export function CaseSearch({ session, onOpen }: { session: Session; onOpen: (id: string) => void }) {
  const [typed, setTyped] = useState("");
  const [ending, setEnding] = useState("");
  const found = useQuery({
    queryKey: ["cases", session.userId, "search", ending],
    queryFn: ({ signal }) => api<CaseRecord[]>(`/cases/search?ending=${encodeURIComponent(ending)}`, session.token, { signal }),
    enabled: !!ending,
    retry: false,
  });
  return (
    <div className="space-y-3">
      <form className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => { event.preventDefault(); setEnding(typed.trim()); }}>
        <label className="block max-w-sm grow">
          <span className="text-sm font-medium">Find a case by order number or case ID</span>
          <input className="field" value={typed} placeholder="Last 3 or more digits, for example 123" autoComplete="off"
            required minLength={3} maxLength={20} pattern="[A-Za-z0-9\-]+"
            onChange={(event) => { setTyped(event.target.value); if (!event.target.value) setEnding(""); }} />
        </label>
        <button className="button-secondary" type="submit">Find</button>
      </form>
      {found.isFetching && <p role="status" className="text-sm text-slate-600">Searching…</p>}
      {found.error && <p role="alert">{found.error.message}</p>}
      {found.data?.length === 0 && <p role="status" className="text-sm text-slate-600">No case you can open has an order number or ID ending in “{ending}”.</p>}
      {!!found.data?.length && <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
        {found.data.map((item) => <li key={item.case_id}>
          <button onClick={() => onOpen(item.case_id)} className="flex w-full items-center justify-between gap-3 px-6 py-3 text-left hover:bg-indigo-50/50">
            <span className="truncate">{item.subject} <span className="text-xs text-slate-500">{item.case_id}</span></span>
            <StatusBadge status={item.status} />
          </button>
        </li>)}
      </ul>}
    </div>
  );
}
