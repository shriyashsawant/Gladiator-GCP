// Why something was done. Used by the case page and the administrator.
import { splitReason, type HistoryEvent } from "./history-labels";

export function HistoryReason({ event }: { event: HistoryEvent }) {
  const { summary, details } = splitReason(event);
  return (
    <>
      <p className="whitespace-pre-wrap text-slate-700 [overflow-wrap:anywhere]">{summary}</p>
      {details && <details className="mt-1 text-xs text-slate-500">
        <summary className="cursor-pointer">Rules and past cases used</summary>
        <p className="mt-1 whitespace-pre-wrap">{details}</p>
      </details>}
    </>
  );
}
