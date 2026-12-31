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
import { ClassificationPanel, PriorityBadge, SentBack, TypeLabel } from "./classification";
import { Progress } from "./progress";

// Reasons mention files by their stored name. Show the name the customer used.
const withRealNames = (text: string, names: Record<string, string> = {}) =>
  Object.entries(names).reduce((done, [stored, real]) => done.replaceAll(stored, real), text);

const VIEWS = ["Email and files", "Rules and past cases", "History"] as const;
type View = (typeof VIEWS)[number];

type Props = {
  item: CaseRecord; session: Session; failed: boolean; pending: boolean;
  onBack: () => void; onRestore: (reason: string) => void; onProcess: () => void; onReview: (review: Review) => void;
};

export function CaseDetail({ item, session, failed, pending, onBack, onRestore, onProcess, onReview }: Props) {
  const [reason, setReason] = useState("");
  const attachments = [...new Set([...item.files, ...item.image_refs])];
  const extractedAttachments = item.extracted_attachments ?? [];
  const [view, setView] = useState<View>("Email and files");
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
            <SentBack item={item} />
          </div>
          <StatusBadge status={item.status} />
        </div>
        <div className="overflow-x-auto rounded-lg border border-slate-200">
          <table className="table">
            <thead><tr><th>Type</th><th>Priority</th>{facts.map(([label]) => <th key={label}>{label}</th>)}</tr></thead>
            <tbody><tr>
              <td><TypeLabel item={item} /></td>
              <td><PriorityBadge item={item} /></td>
              {facts.map(([label, value]) => <td key={label} className={label === "Why" ? "" : "whitespace-nowrap"}>{value}</td>)}
            </tr></tbody>
          </table>
        </div>
        <Progress item={item} />
      </div>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_26rem]">
        <div className="min-w-0 space-y-4">
          <ClassificationPanel item={item} />
          <div className="flex flex-wrap border-b border-slate-300" aria-label="Case views">
            {VIEWS.map((name) => <button key={name} aria-pressed={view === name} onClick={() => setView(name)}
              className={`-mb-px border-b-2 px-3 py-2 text-sm font-semibold ${view === name
                ? "border-indigo-600 text-indigo-700" : "border-transparent text-slate-500 hover:text-slate-900"}`}>
              {name}
            </button>)}
          </div>
          {/* Hidden, not removed, so a file being added or opened is not interrupted. */}
          <div className={view === "Email and files" ? "space-y-4" : "hidden"}>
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
          </div>
          <div className={view === "Rules and past cases" ? "" : "hidden"}>
            <SourceReferences item={item} />
            {!item.sops && <p className="panel text-sm text-slate-500">Rules are searched when the case is processed.</p>}
          </div>
          <div className={view === "History" ? "" : "hidden"}>
            <History caseId={item.case_id} session={session}
              changed={item.version > 1 || item.status !== "RECEIVED"} />
          </div>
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
        </aside>
      </div>
    </section>
  );
}
