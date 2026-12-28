"use client";

import { useEffect, useState } from "react";
import { downloadAttachment } from "./attachment-download";

type Props = { caseId: string; path: string; image: boolean; token: string; label?: string };

export function Attachment({ caseId, path, image, token, label }: Props) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const name = path.split("/").pop() || "attachment"; // the stored name, used to fetch it
  const shown = label || name;

  // Images are shown at once. Other files are fetched only when asked for.
  useEffect(() => {
    const controller = new AbortController();
    let objectUrl = "";
    setUrl("");
    setError("");
    setPending(false);
    if (!image && attempt === 0) return;
    setPending(true);
    downloadAttachment(caseId, name, token, controller.signal).then((blob) => {
      if (controller.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob);
      setUrl(objectUrl);
    }).catch(() => {
      if (!controller.signal.aborted) setError("Cannot load this file. Check your access or sign in again.");
    }).finally(() => {
      if (!controller.signal.aborted) setPending(false);
    });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [caseId, name, token, image, attempt]);

  return (
    <li className="rounded-lg bg-slate-50 p-3">
      <p className="break-all text-sm font-medium">{shown}</p>
      {error && <p role="alert" className="mt-2 text-red-700">{error}</p>}
      {!url && <button className="button-secondary mt-2" disabled={pending} onClick={() => setAttempt(attempt + 1)}>
        {pending ? "Loading…" : error ? "Retry download" : "Get file"}
      </button>}
      {url && image && <img src={url} alt={`Email attachment: ${shown}`}
        onError={() => setError("This image cannot be displayed. You can still save the original file.")}
        className="mt-3 max-h-96 max-w-full rounded object-contain" />}
      {url && <a href={url} download={shown} className="mt-2 inline-block text-sm text-indigo-700 underline">Save {shown}</a>}
    </li>
  );
}
