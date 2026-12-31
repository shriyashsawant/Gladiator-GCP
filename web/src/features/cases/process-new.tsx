// One button to read and classify every new email, on all pages.
"use client";

import { useState } from "react";
import { api } from "@/lib/api-client";
import { processEach } from "./inbox-rules";

type Props = { token: string; ids: string[]; onDone: (message: string) => void };

export function ProcessNew({ token, ids, onDone }: Props) {
  const [running, setRunning] = useState<{ now: number; of: number } | null>(null);

  async function start() {
    const of = ids.length;
    const result = await processEach(
      ids,
      (id) => api(`/cases/${encodeURIComponent(id)}/process`, token, { method: "POST" }),
      (now) => setRunning({ now, of }),
    );
    setRunning(null);
    const problems = [
      result.failed ? `${result.failed} failed` : "",
      result.left ? `stopped with ${result.left} not tried` : "",
    ].filter(Boolean);
    onDone([`${result.done} of ${of} emails processed`, ...problems].join(", ") + ".");
  }

  if (running) return <p role="status" className="text-sm font-medium text-indigo-700">
    Processing {running.now} of {running.of}… keep this page open
  </p>;
  if (!ids.length) return null;
  return <button className="button-primary" onClick={() => void start()}>
    Process {ids.length} new {ids.length === 1 ? "email" : "emails"}
  </button>;
}
