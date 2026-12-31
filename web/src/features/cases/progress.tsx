// How far a case has got, and what went wrong if it stopped.
import type { CaseRecord } from "./types";
import { progressSteps } from "./case-labels";

const LOOK = {
  done: "border-emerald-500 text-emerald-700",
  now: "border-indigo-600 text-indigo-700",
  problem: "border-rose-500 text-rose-700",
  later: "border-slate-200 text-slate-400",
};
const MARK = { done: "✓ ", now: "● ", problem: "! ", later: "" };

export function Progress({ item }: { item: CaseRecord }) {
  return (
    <section aria-label="Case progress">
      <ol className="grid grid-cols-4 gap-2">
        {progressSteps(item).map((step) => (
          <li key={step.name} aria-current={step.state === "now" ? "step" : undefined}
            className={`border-t-2 pt-1.5 text-xs font-semibold ${LOOK[step.state]}`}>
            {MARK[step.state]}{step.name}
          </li>
        ))}
      </ol>
      {item.processing_failed && <p role="alert" className="mt-3 text-sm text-rose-700">
        Processing stopped with an error. Press Retry to continue from the last saved step.
      </p>}
      {item.status === "NEEDS_INFORMATION" && <p className="mt-3 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900">
        {item.recommendation?.reason ?? "A person needs to read this case."}
      </p>}
    </section>
  );
}
