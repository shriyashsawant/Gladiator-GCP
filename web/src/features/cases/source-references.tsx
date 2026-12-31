// The rules and past cases behind a case (EDM-09).
import type { CaseRecord, Reference, SopHit } from "./types";

function Empty({ children }: { children: string }) {
  return <p className="mt-2 text-sm text-slate-600">{children}</p>;
}

function Source({ id, excerpt, version, section, open = true }: {
  id: string; excerpt: string; version?: string; section?: string; open?: boolean;
}) {
  return (
    <li className="border-t border-slate-100 pt-3">
      <details open={open}>
        <summary className="cursor-pointer text-sm font-semibold">{id}</summary>
        {version && <p className="mt-1 text-xs text-slate-600">Version {version} · closest section: {section}</p>}
        <blockquote className="mt-3 whitespace-pre-wrap border-l-2 border-slate-300 pl-3 text-sm leading-6">
          {excerpt || "No passage provided."}
        </blockquote>
      </details>
    </li>
  );
}

function SopBlock({ hits, status }: { hits: SopHit[]; status: string }) {
  return (
    <section className="panel" aria-labelledby="sop-references">
      <h3 id="sop-references" className="heading">Standard operating procedures (SOPs)</h3>
      {!hits.length ? <Empty>{status === "no_match" ? "No matching SOP was found." : "No SOP passages available."}</Empty> :
        <ul className="mt-3 space-y-3">{hits.map((hit, index) => <Source open={index === 0} key={`${hit.sop_id}-${hit.version}-${hit.section}`}
          id={hit.sop_id} version={hit.version} section={hit.section} excerpt={hit.excerpt} />)}</ul>}
    </section>
  );
}

function PolicyBlock({ policies }: { policies: Reference[] }) {
  return (
    <section className="panel" aria-labelledby="policy-references">
      <h3 id="policy-references" className="heading">Customer policies</h3>
      {!policies.length ? <Empty>No policy passages available.</Empty> :
        <ul className="mt-3 space-y-3">{policies.map((policy) => <Source open={false} key={policy.doc_id}
          id={policy.doc_id} excerpt={policy.excerpt} />)}</ul>}
    </section>
  );
}

function PastCasesBlock({ history }: { history: Reference[] }) {
  return (
    <section className="panel" aria-labelledby="past-case-references">
      <h3 id="past-case-references" className="heading">Similar past cases</h3>
      <p className="mt-1 text-xs font-medium text-amber-800">For information only. Past cases do not set policy or decide this case.</p>
      {!history.length ? <Empty>No similar past cases available.</Empty> :
        <ul className="mt-3 space-y-3">{history.map((item) => <Source open={false} key={item.doc_id}
          id={item.doc_id} excerpt={item.excerpt} />)}</ul>}
    </section>
  );
}

export function SourceReferences({ item }: { item: CaseRecord }) {
  const result = item.sops;
  if (!result) return null; // not searched yet, so there is nothing to claim
  return (
    <div className="space-y-4" aria-label="Sources behind the recommendation">
      <SopBlock hits={result.hits} status={result.status} />
      <PolicyBlock policies={result.policies} />
      <PastCasesBlock history={result.history} />
    </div>
  );
}
