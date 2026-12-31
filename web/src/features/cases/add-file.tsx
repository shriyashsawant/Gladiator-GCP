// Add one more file to a case. The case is then read again.
"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Session } from "../auth/session";
import type { CaseRecord } from "./types";
import { isDecided } from "./case-actions";

export function AddFile({ item, session }: { item: CaseRecord; session: Session }) {
  const client = useQueryClient();
  const add = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api(`/cases/${encodeURIComponent(item.case_id)}/documents`, session.token, { method: "POST", body: form });
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ["cases", session.userId] }),
  });
  // Only whoever holds an undecided case may add to it. The server checks this too.
  const officer = session.role === "dispute_resolution_officer";
  const mine = officer ? item.assigned_to === session.userId : !item.assigned_to;
  if (!mine || isDecided(item)) return null;
  return (
    <label className="mt-4 block text-sm">
      <span className="font-medium">{add.isPending ? "Adding…" : "Add a file (the case must then be processed again)"}</span>
      <input type="file" className="field" disabled={add.isPending}
        accept=".eml,.txt,.pdf,.docx,.png,.jpg,.jpeg,.webp"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) add.mutate(file);
          event.target.value = "";
        }} />
      {add.error && <span role="alert" className="text-rose-800">{add.error.message}</span>}
      {add.isSuccess && <span role="status" className="text-emerald-700">File added.</span>}
    </label>
  );
}
