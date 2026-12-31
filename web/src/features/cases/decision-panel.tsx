// The suggested step, the draft reply, and the decision (EDM-13).
"use client";

import { useState } from "react";
import type { Session } from "../auth/session";
import type { CaseRecord, Review } from "./types";
import { reviewOptions } from "./case-actions";
import { readable } from "./case-labels";

type Props = { item: CaseRecord; session: Session; pending: boolean; onReview: (review: Review) => void };
type Choice = "approve" | "reject" | "send_back" | "escalate";

const CHOICE_NAMES: Record<Choice, string> = {
  approve: "Approve", reject: "Reject", send_back: "Send back", escalate: "Send to officer",
};
const WRITER = { template: "from an approved template", fallback: "no suitable wording, please write it" };

export function DecisionPanel({ item, session, pending, onReview }: Props) {
  const draft = item.draft?.draft_text ?? "";
  const { waitingFor, canDecide, canEscalate, canSendBack } = reviewOptions(item, session);
  const choices: Choice[] = [
    ...(canDecide ? ["approve" as const, "reject" as const] : []),
    ...(canEscalate ? ["escalate" as const] : []),
    ...(canSendBack ? ["send_back" as const] : []),
  ];
  const [text, setText] = useState(draft);
  const [reason, setReason] = useState("");
  const [instead, setInstead] = useState("");
  const [chosen, setChosen] = useState<Choice>();
  const choice = chosen ?? (canDecide ? "approve" : choices[0]);
  const action = item.recommendation?.action_code;
  const edited = text.trim() !== draft.trim();
  const incomplete = pending || !reason.trim()
    || (choice === "reject" && !instead.trim())
    || (choice === "approve" && !!draft && !text.trim());

  function submit() {
    if (choice === "approve") {
      onReview(edited ? { decision: "edit", reason, edited_text: text } : { decision: "approve", reason });
    } else if (choice === "reject") {
      onReview({ decision: "reject", reason, chosen_action: instead });
    } else if (choice) {
      onReview({ decision: choice, reason });
    }
  }

  const submitName = {
    approve: edited ? "Approve edited reply" : draft ? "Approve reply" : "Approve without a reply",
    reject: "Reject suggestion",
    send_back: "Send back to the support agent",
    escalate: "Send to the dispute officer",
  };

  return (
    <section className="panel border-t-4 border-t-indigo-600" aria-label="Decision">
      <p className="text-xs text-slate-500">Suggested next step, waiting for {waitingFor}</p>
      <h3 className="mt-1 text-lg font-semibold">{action ? readable(action) : "No action suggested. A person decides."}</h3>
      <p className="mt-1 text-sm leading-6 text-slate-600">{item.recommendation?.reason}</p>
      {!!item.recommendation?.evidence?.length && <div className="mt-3">
        <p className="text-sm font-medium">Check first</p>
        <ul className="mt-1.5 flex flex-wrap gap-1.5">
          {item.recommendation.evidence.map((name) => <li key={name}
            className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs text-indigo-700">{name}</li>)}
        </ul>
      </div>}

      {(draft || canDecide) && <label className="mt-4 block text-sm font-medium">{draft ? "Draft reply" : "Reply"}
        <span className="ml-2 text-xs font-normal text-slate-500">
          Nothing is sent{item.draft?.written_by && `, ${WRITER[item.draft.written_by]}`}
        </span>
        <textarea className="field leading-6" rows={6} value={text} maxLength={20000} disabled={!canDecide}
          placeholder={draft ? undefined : "There is no draft. Write the reply here."}
          onChange={(event) => setText(event.target.value)} />
      </label>}

      {!choice && <p className="mt-4 text-sm text-slate-600">Only {waitingFor} can decide this.</p>}
      {choice && <div className="mt-4 border-t border-slate-200 pt-4">
        {choices.length > 1 && <fieldset>
          <legend className="text-sm font-medium">Your decision</legend>
          <div className="mt-1.5 grid auto-cols-fr grid-flow-col gap-1 rounded-md bg-slate-100 p-1">
            {choices.map((name) => <label key={name}
              className={`cursor-pointer rounded px-2 py-1.5 text-center text-sm font-medium has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-indigo-500 ${
                choice === name ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
              <input type="radio" name="decision" className="sr-only" checked={choice === name}
                onChange={() => setChosen(name)} />
              {CHOICE_NAMES[name]}
            </label>)}
          </div>
        </fieldset>}

        {choice === "reject" && <label className="mt-3 block text-sm font-medium">What should happen instead?
          <input className="field" value={instead} maxLength={200} onChange={(event) => setInstead(event.target.value)} />
        </label>}
        <label className="mt-3 block text-sm font-medium">Reason
          <span className="ml-2 text-xs font-normal text-slate-500">Saved in history</span>
          <input className="field" value={reason} maxLength={1000} onChange={(event) => setReason(event.target.value)} />
        </label>
        <button className="button-primary mt-3 w-full" disabled={incomplete} onClick={submit}>{submitName[choice]}</button>
      </div>}
    </section>
  );
}
