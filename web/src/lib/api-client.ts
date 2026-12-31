// Every call to the backend goes through here.
export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  const response = await fetch(`/api${path}`, { ...init, headers, cache: "no-store" });
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new ApiError("The API is unavailable. Please try again later.", response.status);
  }
  const body = await response.json();
  // The server no longer accepts the saved sign-in: the page signs the person out.
  if (response.status === 401 && token) globalThis.dispatchEvent?.(new Event("signed-out"));
  if (!response.ok) throw new ApiError(body.message ?? "Request failed", response.status);
  return body as T;
}
