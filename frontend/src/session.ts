import { readEvents } from "./stream";
import type { StreamEvent } from "./types";
import { base } from "./api";

let token = sessionStorage.getItem("twiggy");
export function session() {
  return token;
}
export function setToken(value: string | null) {
  token = value;
  if (value) sessionStorage.setItem("twiggy", value);
  else sessionStorage.removeItem("twiggy");
  window.dispatchEvent(new Event("session"));
}
export function explain(e: unknown) {
  if (e instanceof TypeError)
    return "Could not reach Twiggy. Check your connection and try again.";
  if (e instanceof DOMException)
    return "Request interrupted. Refresh your cart and orders before retrying.";
  return e instanceof Error
    ? e.message
    : "Something went wrong. Please try again.";
}
async function request(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
) {
  const auth = token;
  const headers: Record<string, string> = {};
  if (auth) headers.Authorization = "Bearer " + auth;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(base + "/api" + path, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers,
    signal: signal ?? AbortSignal.timeout(30000),
    body: JSON.stringify(body),
    cache: "no-store",
    redirect: "error",
  });
  if (!response.ok) {
    if (response.status === 401 && auth && auth === token) {
      setToken(null);
      window.dispatchEvent(new Event("expired"));
    }
    const data = await response.json().catch(() => null);
    throw Error(data?.error?.message || "Request failed. Please try again.");
  }
  return response;
}
export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
  signal?: AbortSignal,
): Promise<T> {
  const res = await request(path, body, method, signal);
  return res.status === 204 ? (undefined as T) : res.json();
}
export async function stream(
  path: string,
  body: unknown,
  signal: AbortSignal,
  onEvent: (e: StreamEvent) => void,
) {
  const response = await request(
    path,
    body,
    undefined,
    AbortSignal.any([signal, AbortSignal.timeout(body ? 205000 : 315000)]),
  );
  if (
    !response.body ||
    !response.headers.get("content-type")?.includes("text/event-stream")
  )
    throw Error("Stream unavailable.");
  await readEvents(response.body, onEvent);
}
