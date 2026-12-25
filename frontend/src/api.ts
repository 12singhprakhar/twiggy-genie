export const base = (
  import.meta.env.VITE_API_URL || (import.meta.env.PROD ? window.location.origin : "http://127.0.0.1:8000")
).replace(/\/+$/, "");

export const api = {
  async probe(
    path: "/health" | "/ready",
    signal: AbortSignal,
  ): Promise<boolean> {
    const response = await fetch(base + path, {
      signal: AbortSignal.any([signal, AbortSignal.timeout(10000)]),
      cache: "no-store",
    });
    if (!response.ok) return false;
    const body: unknown = await response.json();
    return (
      typeof body === "object" &&
      body !== null &&
      "status" in body &&
      body.status === (path === "/health" ? "ok" : "ready")
    );
  },
};
