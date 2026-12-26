import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { LoaderCircle } from "lucide-react";
import { Brand } from "./Art";
import { api } from "./api";

export function BackendReady({ children }: { children: ReactNode }) {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<
    "checking" | "warming" | "ready" | "offline"
  >("checking");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let retry: number | undefined;
    const warming = window.setTimeout(() => setState("warming"), 2500);
    const deadline = window.setTimeout(() => {
      controller.abort();
      window.clearTimeout(retry);
      setState("offline");
    }, 90000);

    // Probe only. The session client never retries a user's action.
    async function check() {
      const ready = await api.probe("/ready", signal).catch(() => false);
      if (signal.aborted) return;
      if (!ready) {
        retry = window.setTimeout(check, 4000);
        return;
      }
      window.clearTimeout(warming);
      window.clearTimeout(deadline);
      setState("ready");
    }
    void check();
    return () => {
      controller.abort();
      window.clearTimeout(retry);
      window.clearTimeout(warming);
      window.clearTimeout(deadline);
    };
  }, [attempt]);

  if (state === "ready") return children;
  return (
    <main className="startup">
      <Brand />
      {state === "offline" ? (
        <>
          <h1>We couldn’t reach Twiggy</h1>
          <p role="alert">Check your connection or try again in a moment.</p>
          <button
            className="primary"
            onClick={() => {
              setState("checking");
              setAttempt((value) => value + 1);
            }}
          >
            Check again
          </button>
          <Link to="/status">View service status</Link>
        </>
      ) : (
        <>
          <LoaderCircle className="spin" aria-hidden="true" />
          <h1 role="status">
            {state === "warming"
              ? "Waking up Twiggy…"
              : "Connecting to Twiggy…"}
          </h1>
          {state === "warming" && (
            <p>
              The first visit can take a minute. We’ll open the app as soon as
              it’s ready.
            </p>
          )}
        </>
      )}
    </main>
  );
}
