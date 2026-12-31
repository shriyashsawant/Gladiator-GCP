// Submitting emails (EDM-01, EDM-02): upload .eml files, or write one in a pop-up.
"use client";

import { useRef, type FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { CaseRecord } from "./types";

export type Result = { label: string; case?: CaseRecord; error?: string };
type Typed = { sender: string; subject: string; body: string };

// One at a time, so a refused file does not stop the others.
export async function uploadEmails(files: File[], token: string): Promise<Result[]> {
  const results: Result[] = [];
  for (const file of files) {
    const form = new FormData();
    form.append("file", file);
    try {
      results.push({ label: file.name, case: await api<CaseRecord>("/cases/eml", token, { method: "POST", body: form }) });
    } catch (error) {
      results.push({ label: file.name, error: error instanceof Error ? error.message : "Could not upload the file." });
    }
  }
  return results;
}

// `stay` means the person wants to write another, so no case is opened.
type Props = { token: string; onDone: (results: Result[], stay?: boolean) => void };

export function EmailIntake({ token, onDone }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const upload = useMutation({
    mutationFn: (files: File[]) => uploadEmails(files, token),
    onSuccess: (results) => onDone(results),
  });
  const typed = useMutation({
    mutationFn: (email: Typed) => api<CaseRecord>("/cases", token, { method: "POST", body: JSON.stringify(email) }),
  });
  const refused = upload.data?.filter((result) => result.error) ?? [];

  async function write(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const another = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "another";
    const fields = new FormData(form);
    const text = (name: keyof Typed) => String(fields.get(name)).trim();
    const item = await typed.mutateAsync({ sender: text("sender"), subject: text("subject"), body: text("body") })
      .catch(() => null); // the pop-up shows the reason and keeps what was typed
    if (!item) return;
    form.reset();
    if (!another) dialog.current?.close();
    onDone([{ label: item.subject, case: item }], another);
  }

  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex gap-3">
        <button className="button-secondary" type="button"
          onClick={() => { typed.reset(); dialog.current?.showModal(); }}>Write an email</button>
        <label className={`button-primary inline-flex items-center ${upload.isPending ? "opacity-50" : "cursor-pointer"}`}>
          {upload.isPending ? `Uploading ${upload.variables.length}…` : "Upload .eml files"}
          <input type="file" accept=".eml" multiple className="sr-only" disabled={upload.isPending}
            onChange={(event) => {
              const files = Array.from(event.currentTarget.files ?? []);
              event.currentTarget.value = ""; // so the same files can be chosen again
              if (files.length) upload.mutate(files);
            }} />
        </label>
      </div>

      {!!refused.length && <div role="alert" className="rounded-lg bg-rose-50 px-4 py-3 text-sm text-rose-800">
        <p className="font-semibold">Not uploaded</p>
        <ul className="mt-1 space-y-1">
          {refused.map((result, index) => <li key={index} className="break-words">
            <strong>{result.label}</strong>: {result.error}
          </li>)}
        </ul>
        <button className="mt-2 underline" type="button" onClick={() => upload.reset()}>Dismiss</button>
      </div>}

      <dialog ref={dialog} aria-labelledby="write-title"
        className="m-auto w-full max-w-lg rounded-2xl p-6 shadow-2xl backdrop:bg-slate-900/50">
        <h2 id="write-title" className="text-lg font-semibold">Write an email</h2>
        <p className="mt-1 text-sm text-slate-600">For a message that did not arrive as a file.</p>
        <form onSubmit={write} className="mt-4 space-y-3">
          <label className="block text-sm font-medium">Customer&apos;s email address
            <input className="field" type="email" name="sender" required maxLength={254} />
          </label>
          <label className="block text-sm font-medium">Subject
            <input className="field" name="subject" required maxLength={200} />
          </label>
          <label className="block text-sm font-medium">Message
            <textarea className="field" name="body" required maxLength={20_000} rows={6} />
          </label>
          {typed.error && <p role="alert" className="text-sm text-rose-700">{typed.error.message}</p>}
          {typed.isSuccess && <p role="status" className="text-sm text-emerald-700">Saved. Write the next one.</p>}
          <div className="flex flex-wrap justify-end gap-3">
            <button className="button-secondary" type="button" onClick={() => dialog.current?.close()}>Cancel</button>
            <button className="button-secondary" value="another" disabled={typed.isPending}>Save and write another</button>
            <button className="button-primary" value="open" disabled={typed.isPending}>
              {typed.isPending ? "Saving…" : "Create case"}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
