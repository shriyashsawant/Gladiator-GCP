// The suggested step, the draft reply, and the buttons to decide (EDM-13).
"use client";

import { useState } from "react";
import type { Session } from "../auth/session";
import type { CaseRecord, Review } from "./types";
import { reviewOptions } from "./case-actions";

type Props = { item: CaseRecord; session: Session; pending: boolean; onReview: (review: Review) => void };

const WRITER = {
  template: "approved template",
  fallback: "no suitable wording, please write it",
};

const readable = (code: string) => code.charAt(0).toUpperCase() + code.slice(1).replaceAll("_", " ");

export function DecisionPanel({ item, session, pending, onReview }: Props) {
  const draft = item.draft?.draft_text ?? "";
  const [text, setText] = useState(draft);
  const [reason, setReason] = useState("");
  const [instead, setInstead] = useState("");
  const { waitingFor, canDecide, canEscalate, canSendBack } = reviewOptions(item, session);
  const action = item.recommendation?.action_code;
  const edited = text.trim() !== draft.trim();
  const blocked = pending || !reason.trim();

  return (
    <section className="panel border-l-4 border-l-indigo-500" aria-label="Decision">
      <h3 className="heading">Suggested next step · waiting for {waitingFor}</h3>
      <p className="mt-3 text-lg font-semibold">{action ? readable(action) : "No action suggested. A person decides."}</p>
      <p className="mt-1 text-sm text-slate-600">{item.recommendation?.reason}</p>
      {!!item.recommendation?.evidence?.length && <div className="mt-3">
        <p className="text-sm font-medium">Check before deciding</p>
        <ul className="mt-1 space-y-1 text-sm">
          {item.recommendation.evidence.map((name) => <li key={name}>
            <label className="flex items-start gap-2"><input type="checkbox" className="mt-1" />{name}</label>
          </li>)}
        </ul>
      </div>}

      {(draft || canDecide) && <label className="mt-4 block text-sm font-medium">{draft ? "Draft reply" : "Reply"} (nothing is sent)
        {item.draft?.written_by && <span className="ml-2 font-normal text-slate-500">· {WRITER[item.draft.written_by]}</span>}
        <textarea className="field" rows={4} value={text} maxLength={20000} disabled={!canDecide}
          placeholder={draft ? undefined : "There is no draft. Write the reply here."}
          onChange={(event) => setText(event.target.value)} />
      </label>}

      {!canDecide && !canEscalate && <p className="mt-4 text-sm text-slate-600">Only {waitingFor} can decide this.</p>}
      {(canDecide || canEscalate) && <label className="mt-4 block text-sm font-medium">Your reason (saved in history)
        <input className="field" value={reason} maxLength={1000} onChange={(event) => setReason(event.target.value)} />
      </label>}

      {canDecide && <div className="mt-3 flex flex-wrap items-end gap-3">
        <button className="button-primary" disabled={blocked || (!!draft && !text.trim())}
          onClick={() => onReview(edited ? { decision: "edit", reason, edited_text: text } : { decision: "approve", reason })}>
          {edited ? "Approve edited reply" : draft ? "Approve" : "Approve without a reply"}
        </button>
        <label className="block flex-1 text-sm font-medium">To reject, say what should happen instead
          <input className="field" value={instead} maxLength={200} onChange={(event) => setInstead(event.target.value)} />
        </label>
        <button className="button-secondary" disabled={blocked || !instead.trim()}
          onClick={() => onReview({ decision: "reject", reason, chosen_action: instead })}>Reject</button>
      </div>}
      {canEscalate && <button className="button-primary mt-3" disabled={blocked}
        onClick={() => onReview({ decision: "escalate", reason })}>Send to the dispute officer</button>}
      {canSendBack && <button className="button-secondary mt-3" disabled={blocked}
        onClick={() => onReview({ decision: "send_back", reason })}>Send back to the support agent</button>}
    </section>
  );
}
