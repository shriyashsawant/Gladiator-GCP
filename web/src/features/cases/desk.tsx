// The inbox page: the list or the open case, with any message above it.
"use client";

import { ApiError } from "@/lib/api-client";
import type { Session } from "../auth/session";
import { Inbox } from "./inbox";
import { CaseDetail } from "./case-detail";
import { needsRetry } from "./case-actions";
import { EmailIntake } from "./email-intake";
import { useDesk } from "./use-desk";

export function Desk({ session }: { session: Session }) {
  const { list, detail, action, selected, tab, setTab, notice, open, submitted } = useDesk(session);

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
