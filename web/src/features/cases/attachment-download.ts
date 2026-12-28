// Fetches one file with the sign-in token.
export async function downloadAttachment(caseId: string, name: string, token: string, signal: AbortSignal) {
  const path = `/api/cases/${encodeURIComponent(caseId)}/files/${encodeURIComponent(name)}`;
  const response = await fetch(path, {
    headers: { Authorization: `Bearer ${token}` }, signal, cache: "no-store",
  });
  if (!response.ok) throw new Error("Cannot load this file. Check your access or sign in again.");
  return response.blob();
}
