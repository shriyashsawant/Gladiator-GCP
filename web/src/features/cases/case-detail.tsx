"use client";

import { useState } from "react";
import type { Session } from "../auth/session";
import type { CaseRecord } from "./types";
import { deadlineLabel } from "./inbox-rules";
import { Attachment } from "./attachment";

type Props = {
  item: CaseRecord; session: Session; demo: boolean; failed: boolean; pending: boolean;
  onBack: () => void; onRestore: (reason: string) => void; onProcess: () => void;
};

export function CaseDetail({ item, session, demo, failed, pending, onBack, onRestore, onProcess }: Props) {
  const [reason, setReason] = useState("");
  const attachments = [...new Set([...item.files, ...item.image_refs])];
  return (
    <section className="mt-6 space-y-5">
      <button className="button-secondary" onClick={onBack} disabled={pending}>← Back to inbox</button>
      <div className="panel">
        <p className="text-sm text-slate-500">{item.case_id} · {item.status.replaceAll("_", " ")}</p>
        <h2 className="mt-2 text-2xl font-semibold">{item.subject}</h2>
        <p className="mt-3 break-all">From: {item.sender}</p>
        <p className="mt-2">Act by: {deadlineLabel(item.act_by)}</p>
        <p className="mt-1 text-slate-600">Why: {item.reasons.join(" · ") || "Reason not available yet"}</p>
      </div>
      {(failed || item.status === "RECEIVED") && <div className="panel">
        <p>{failed ? "Processing failed. Retry to continue from the last saved checkpoint." : "This case has not finished processing."}</p>
        <button className="button-primary mt-3" disabled={pending} onClick={onProcess}>
          {pending ? "Processing…" : failed ? "Retry" : "Process case"}
        </button>
      </div>}
      <div className="panel">
        <h3 className="text-lg font-semibold">Cleaned email</h3>
        <p className="mt-3 whitespace-pre-wrap break-words">{item.body || "Cleaned text is not available yet."}</p>
      </div>
      <div className="panel">
        <h3 className="text-lg font-semibold">Attachments and source files</h3>
        {!attachments.length && <p className="mt-3">No attachments available.</p>}
        <ul className="mt-3 space-y-3">{attachments.map((path) => (
          <Attachment key={path} caseId={item.case_id} path={path} image={item.image_refs.includes(path)}
            token={session.token} demo={demo} />
        ))}</ul>
        {!!item.skipped_files.length && <p className="mt-3 text-sm text-slate-600">Not retained: {item.skipped_files.join(", ")}</p>}
      </div>
      {item.status === "SUPPRESSED" && <div className="panel">
        <h3 className="text-lg font-semibold">Marked as no reply needed</h3>
        {session.role === "customer_support_agent" ? (
          <form onSubmit={(event) => { event.preventDefault(); if (reason.trim()) onRestore(reason.trim()); }} className="mt-3 space-y-3">
            <label htmlFor="restore-reason" className="block">Why should this case be restored?</label>
            <textarea id="restore-reason" value={reason} onChange={(event) => setReason(event.target.value)}
              required maxLength={1000} className="w-full rounded-lg border border-slate-300 p-3" />
            <button className="button-primary" disabled={pending || !reason.trim()}>{pending ? "Restoring…" : "Restore"}</button>
          </form>
        ) : <p className="mt-3">A support agent can restore this case.</p>}
      </div>}
    </section>
  );
}
