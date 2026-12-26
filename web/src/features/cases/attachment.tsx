"use client";

import { useEffect, useState } from "react";
import { demoImage } from "./demo-cases";

type Props = { caseId: string; path: string; image: boolean; token: string; demo: boolean };

export function Attachment({ caseId, path, image, token, demo }: Props) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const name = path.split("/").pop() || "attachment";

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl = "";
    setUrl("");
    setError("");
    async function load() {
      try {
        const blob = demo ? new Blob([demoImage], { type: "image/svg+xml" }) : await fetchFile();
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      } catch {
        if (!controller.signal.aborted) setError("Cannot load this attachment. Check your access or sign in again.");
      }
    }
    async function fetchFile() {
      const response = await fetch(`/api/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(name)}`, {
        headers: { Authorization: `Bearer ${token}` }, signal: controller.signal, cache: "no-store",
      });
      if (!response.ok) throw new Error("Attachment unavailable");
      return response.blob();
    }
    void load();
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [caseId, name, token, demo]);

  return (
    <li className="rounded-lg border border-slate-200 p-4">
      <p className="break-all font-medium">{name}</p>
      {error && <p role="alert" className="mt-2 text-red-700">{error}</p>}
      {!url && !error && <p role="status">Loading attachment…</p>}
      {url && image && <img src={url} alt={`Email attachment: ${name}`} className="mt-3 max-h-96 max-w-full rounded object-contain"
        onError={() => setError("This image cannot be displayed. You can download it instead.")} />}
      {url && <a href={url} download={name} className="mt-3 inline-block text-blue-700 underline">Download {name}</a>}
    </li>
  );
}
