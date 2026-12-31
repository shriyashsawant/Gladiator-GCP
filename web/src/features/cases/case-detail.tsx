// One case: the masked email, the next step, the facts and the files.
"use client";

import { useState } from "react";
import type { Session } from "../auth/session";
import type { CaseRecord, Review } from "./types";
import { isWaiting } from "./case-actions";
import { DecisionPanel } from "./decision-panel";
import { History } from "./history";
import { deadlineLabel } from "./inbox-rules";
import { Attachment } from "./attachment";
import { AddFile } from "./add-file";
import { StatusBadge } from "./status-badge";
import { SourceReferences } from "./source-references";
import { ClassificationPanel, ClassificationTags } from "./classification";
import { Progress } from "./progress";

// Reasons mention files by their stored name. Show the name the customer used.
const withRealNames = (text: string, names: Record<string, string> = {}) =>
  Object.entries(names).reduce((done, [stored, real]) => done.replaceAll(stored, real), text);

type Props = {
  item: CaseRecord; session: Session; failed: boolean; pending: boolean;
  onBack: () => void; onRestore: (reason: string) => void; onProcess: () => void; onReview: (review: Review) => void;
};

export function CaseDetail({ item, session, failed, pending, onBack, onRestore, onProcess, onReview }: Props) {
  const [reason, setReason] = useState("");
  const attachments = [...new Set([...item.files, ...item.image_refs])];
  const extractedAttachments = item.extracted_attachments ?? [];
  const facts = [
    ["Case", item.case_id],
    ["Received", deadlineLabel(item.created_at)],
    ...(item.act_by ? [["Act by", deadlineLabel(item.act_by)]] : []),
    ...(item.reasons.length ? [["Why", withRealNames(item.reasons.join(" · "), item.file_names)]] : []),
  ];
  return (
    <section className="space-y-4">
      <button className="text-sm font-medium text-indigo-700 hover:underline disabled:opacity-50"
        onClick={onBack} disabled={pending}>← Back to inbox</button>
      <div className="panel space-y-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-xl font-semibold text-balance">{item.subject}</h2>
            <p className="mt-1 break-all text-sm text-slate-600">{item.sender}</p>
            <div className="mt-2"><ClassificationTags item={item} /></div>
          </div>
          <StatusBadge status={item.status} />
        </div>
        <Progress item={item} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_26rem]">
        <div className="min-w-0 space-y-4">
          <ClassificationPanel item={item} />
          <div className="panel">
            <h3 className="heading">Email <span className="font-normal text-slate-500">· private numbers hidden</span></h3>
            <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-7">{item.body || "Cleaned text is not available yet."}</p>
          </div>
          {extractedAttachments.length > 0 && <section className="panel">
            <h3 className="heading">Text in attachments <span className="font-normal text-slate-500">· private numbers hidden</span></h3>
            <ol className="mt-4 space-y-3">
              {extractedAttachments.map((attachment, index) => <li key={attachment.name}>
                <details open className="rounded-lg border border-slate-200 bg-slate-50">
                  <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">
                    Attachment {index + 1}
                    <span className="ml-2 break-all font-normal text-slate-600">
                      {item.file_names?.[attachment.name] ?? attachment.name}
                    </span>
                  </summary>
                  {attachment.notice && <p className="px-4 pb-2 text-sm text-amber-800">
                    {withRealNames(attachment.notice, item.file_names)}
                  </p>}
                  {attachment.text && <p className="max-h-96 overflow-y-auto whitespace-pre-wrap break-words border-t border-slate-200 bg-white px-4 py-3 text-sm leading-7">
                    {attachment.text}
                  </p>}
                </details>
              </li>)}
            </ol>
          </section>}
          <History caseId={item.case_id} session={session}
            changed={item.version > 1 || item.status !== "RECEIVED"} />
          <SourceReferences item={item} />
        </div>

        {/* First on a narrow screen, so the decision is not below everything. */}
        <aside className="order-first min-w-0 space-y-4 lg:order-none">
          {!failed && isWaiting(item) && item.recommendation &&
            <DecisionPanel key={item.version} item={item} session={session} pending={pending} onReview={onReview} />}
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

          <dl className="panel grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
            {facts.map(([label, value]) => <div key={label} className="contents">
              <dt className="text-slate-500">{label}</dt>
              <dd className="break-words">{value}</dd>
            </div>)}
          </dl>

          <div className="panel">
            <h3 className="heading">Original files <span className="font-normal text-slate-500">· not masked</span></h3>
            {!attachments.length && <p className="mt-3 text-sm">No attachments available.</p>}
            <ul className="mt-3 space-y-2">{attachments.map((path) => (
              <Attachment key={path} caseId={item.case_id} path={path} image={item.image_refs.includes(path)}
                label={item.file_names?.[path.split("/").pop() ?? ""]}
                token={session.token} />
            ))}</ul>
            {!!item.skipped_files.length && <p className="mt-3 text-sm text-slate-600">Not retained: {item.skipped_files.join(", ")}</p>}
            <AddFile item={item} session={session} />
          </div>
        </aside>
      </div>
    </section>
  );
}
