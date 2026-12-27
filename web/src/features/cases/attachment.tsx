"use client";

import { useEffect, useState } from "react";

type Props = { caseId: string; path: string; image: boolean; token: string };

export function Attachment({ caseId, path, image, token }: Props) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  const name = path.split("/").pop() || "attachment";

  // The file needs the sign-in token, so it is fetched here and not linked directly.
  async function load() {
    setError("");
    const file = `/api/cases/${caseId}/files/${encodeURIComponent(name)}`;
    const response = await fetch(file, { headers: { Authorization: `Bearer ${token}` } })
      .catch(() => null);
    if (!response?.ok) return setError("Cannot load this file. Check your access or sign in again.");
    setUrl(URL.createObjectURL(await response.blob()));
  }

  // Images are shown at once. Other files are fetched only when asked for.
  useEffect(() => {
    if (image) void load();
  }, []);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);

  return (
    <li className="rounded-lg bg-slate-50 p-3">
      <p className="break-all text-sm font-medium">{name}</p>
      {error && <p role="alert" className="mt-2 text-red-700">{error}</p>}
      {!url && <button className="button-secondary mt-2" onClick={() => void load()}>Get file</button>}
      {url && image && <img src={url} alt={`Email attachment: ${name}`}
        className="mt-3 max-h-96 max-w-full rounded object-contain" />}
      {url && <a href={url} download={name} className="mt-2 inline-block text-sm text-indigo-700 underline">Save {name}</a>}
    </li>
  );
}
