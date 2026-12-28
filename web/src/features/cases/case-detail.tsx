// One case: the masked email, the next step, the facts and the files.
"use client";

import { useState } from "react";
import type { Session } from "../auth/session";
import type { CaseRecord } from "./types";
import { deadlineLabel } from "./inbox-rules";
import { Attachment } from "./attachment";
import { StatusBadge } from "./status-badge";
import { SourceReferences } from "./source-references";

type Props = {
  item: CaseRecord; session: Session; failed: boolean; pending: boolean;
  onBack: () => void; onRestore: (reason: string) => void; onProcess: () => void;
};

export function CaseDetail({ item, session, failed, pending, onBack, onRestore, onProcess }: Props) {
  const [reason, setReason] = useState("");
  const attachments = [...new Set([...item.files, ...item.image_refs])];
  const documents = attachments.map((path) => path.split("/").pop()!)
    .filter((name) => name !== "message.txt" && /\.(pdf|docx|txt)$/i.test(name));
  const previews = new Map(item.extracted_attachments?.map((entry) => [entry.name, entry]));
  const facts = [
    ["Case", item.case_id],
    ["Received", deadlineLabel(item.created_at)],
    ["Act by", deadlineLabel(item.act_by)],
    ["Why", item.reasons.join(" · ") || "Not sorted yet"],
  ];
  return (
    <section className="space-y-4">
      <button className="button-secondary" onClick={onBack} disabled={pending}>← Inbox</button>
      <div className="panel flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold">{item.subject}</h2>
          <p className="mt-1 break-all text-sm text-slate-600">{item.sender}</p>
        </div>
        <StatusBadge status={item.status} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <div className="panel">
            <h3 className="heading">Cleaned email · private numbers hidden</h3>
            <p className="mt-4 whitespace-pre-wrap break-words leading-7">{item.body || "Cleaned text is not available yet."}</p>
          </div>
          {documents.length > 0 && <section className="panel space-y-3" aria-labelledby="document-text">
            <h3 id="document-text" className="heading">Document text · private numbers hidden</h3>
            {documents.map((name, index) => {
              const preview = previews.get(name);
              const type = name.split(".").pop()?.toUpperCase();
              return <details key={name} open className="rounded-lg border border-slate-200">
                <summary className="cursor-pointer rounded-lg bg-slate-50 px-4 py-3 text-sm font-semibold">
                  {type} · Document {index + 1}
                  <span className="ml-2 break-all font-normal text-slate-600">{name}</span>
                </summary>
                {preview?.notice && <p className="px-4 py-3 text-sm text-amber-900">{preview.notice}</p>}
                {preview?.text && <div tabIndex={0} aria-label={`Text of document ${index + 1}`}
                  className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words px-4 py-3 leading-7">
                  {preview.text}
                </div>}
                {!preview?.text && !preview?.notice && <p className="px-4 py-3 text-sm text-slate-600">
                  {!preview && item.status === "RECEIVED"
                    ? "Select Process case to read this document."
                    : "No readable text available. Open the document under Original files."}
                </p>}
              </details>;
            })}
          </section>}
          <SourceReferences item={item} />
        </div>

        <aside className="space-y-4">
          {(failed || item.status === "RECEIVED") && <div className="panel">
            <h3 className="heading">Next step</h3>
            <p className="mt-3 text-sm">{failed ? "Processing stopped. Retry continues from the last saved step." : "Read the attachments and sort this case."}</p>
            <button className="button-primary mt-3 w-full" disabled={pending} onClick={onProcess}>
              {pending ? "Processing…" : failed ? "Retry" : "Process case"}
            </button>
          </div>}
          {item.status === "SUPPRESSED" && <div className="panel">
            <h3 className="heading">Marked as no reply needed</h3>
            {session.role === "customer_support_agent" ? (
              <form onSubmit={(event) => { event.preventDefault(); if (reason.trim()) onRestore(reason.trim()); }} className="mt-3">
                <label htmlFor="restore-reason" className="text-sm">Why should this case be restored?</label>
                <textarea id="restore-reason" value={reason} onChange={(event) => setReason(event.target.value)}
                  required maxLength={1000} className="field" />
                <button className="button-primary mt-3 w-full" disabled={pending || !reason.trim()}>{pending ? "Restoring…" : "Restore"}</button>
              </form>
            ) : <p className="mt-3 text-sm">A support agent can restore this case.</p>}
          </div>}

          <dl className="panel space-y-3 text-sm">
            {facts.map(([label, value]) => <div key={label}>
              <dt className="heading">{label}</dt>
              <dd className="mt-1 break-all">{value}</dd>
            </div>)}
          </dl>

          <div className="panel">
            <h3 className="heading">Original files · not masked</h3>
            {!attachments.length && <p className="mt-3 text-sm">No attachments available.</p>}
            <ul className="mt-3 space-y-2">{attachments.map((path) => (
              <Attachment key={path} caseId={item.case_id} path={path} image={item.image_refs.includes(path)}
                token={session.token} />
            ))}</ul>
            {!!item.skipped_files.length && <p className="mt-3 text-sm text-slate-600">Not retained: {item.skipped_files.join(", ")}</p>}
          </div>
        </aside>
      </div>
    </section>
  );
}
