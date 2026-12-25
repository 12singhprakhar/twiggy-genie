import { Voice } from "./Voice";
import { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  Check,
  Clock3,
  Flame,
  Leaf,
  LoaderCircle,
  Package,
  ShieldCheck,
  Sparkles,
  Square,
  X,
} from "lucide-react";
import { type Message, type Preview, pretty } from "./types";
import { Bowl } from "./Art";
import { Meal, Restaurant, type Shop } from "./Browse";
import { OrderLink } from "./Orders";
import { Approval } from "./Cart";

const prompts = [
  ["Spicy & vegetarian", "Find spicy vegetarian food under ₹300", Flame],
  ["Quick Jain meals", "Find Jain food with delivery under 30 minutes", Clock3],
  ["Exclude peanuts", "Suggest something without peanuts", ShieldCheck],
  ["Meal ideas", "What should I eat now?", Clock3],
  ["My favourites", "What do I normally order?", Leaf],
  ["Track my order", "Track my latest order", Package],
] as const;
function Welcome({ send, busy }: { send: (s: string) => void; busy: boolean }) {
  return (
    <div className="welcome">
      <Bowl />
      <h1>
        What are you <em>craving?</em>
      </h1>
      <p>I’m Genie, your food assistant. Let’s find something you’ll love.</p>
      <div className="prompts">
        {prompts.map(([title, prompt, Icon]) => (
          <button key={title} disabled={busy} onClick={() => send(prompt)}>
            <span>
              <Icon />
            </span>
            <div>
              <strong>{title}</strong>
              <small>{prompt}</small>
            </div>
            <ArrowUpRight size={16} />
          </button>
        ))}
      </div>
    </div>
  );
}
export function Chat({
  messages,
  shop,
  send,
  stop,
  preview,
  confirmAction,
  streaming,
  retry,
}: {
  messages: Message[];
  shop: Shop;
  send: (s: string) => void;
  stop: () => void;
  preview?: Preview;
  confirmAction: (s: "approve" | "reject") => void;
  streaming: boolean;
  retry?: string;
}) {
  const [listening, listen] = useState(false);
  const [text, set] = useState("");
  const section = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const area = section.current;
    if (area) area.scrollTop = area.scrollHeight;
  }, [messages, preview]);
  const submit = () => {
    if (text.trim() && !shop.busy && !listening) {
      send(text.trim());
      set("");
    }
  };
  return (
    <>
      <div className="scroll" ref={section}>
        {messages.length === 0 ? (
          <Welcome busy={shop.busy || listening} send={send} />
        ) : (
          <div className="messages">
            {messages.map((m, index) => (
              <div key={index} className={"message " + m.role}>
                {m.role === "assistant" && (
                  <h3>
                    <Sparkles size={16} /> Genie
                  </h3>
                )}
                {!!m.trace?.length && (
                  <details className="trace">
                    <summary>
                      {m.trace.length} tool{" "}
                      {m.trace.length === 1 ? "call" : "calls"} · View activity
                    </summary>
                    {m.trace.map((t, j) => (
                      <div key={j}>
                        {t.status === "running" ? (
                          <LoaderCircle className="spin" />
                        ) : t.status === "ok" ? (
                          <Check />
                        ) : (
                          <X />
                        )}
                        <span>
                          {t.summary}
                          <small>
                            {t.tool} · {pretty(t.status)}
                          </small>
                        </span>
                      </div>
                    ))}
                  </details>
                )}
                {m.results ? (
                  <p>
                    {m.text?.startsWith("Suggestions for ") ||
                    m.text?.startsWith("More ") ||
                    m.text?.startsWith("Aapke liye")
                      ? m.text
                      : "Here are your matches."}
                  </p>
                ) : m.text ? (
                  <p>{m.text}</p>
                ) : (
                  streaming && (
                    <small role="status">
                      <LoaderCircle className="spin" /> Working…
                    </small>
                  )
                )}
                {m.results?.restaurants.map((v) => (
                  <Restaurant key={v.id} match={v} shop={shop} />
                ))}
                {m.results?.dishes.map((d) => (
                  <Meal key={d.id} dish={d} shop={shop} />
                ))}
                {m.order && <OrderLink order={m.order} />}
              </div>
            ))}
            {retry && (
              <button
                className="secondary"
                disabled={shop.busy}
                onClick={() => set(retry)}
              >
                Review & retry
              </button>
            )}
            {preview && (
              <Approval
                key={preview.challenge}
                value={preview}
                busy={shop.busy || listening}
                act={confirmAction}
                renew={() => send("Preview order")}
              />
            )}
          </div>
        )}
      </div>
      <footer>
        <Voice
          busy={shop.busy}
          streaming={streaming}
          messages={messages}
          draft={text}
          change={set}
          listening={listening}
          listen={listen}
        />
        <div className="composer">
          <textarea
            aria-label="Message Genie"
            readOnly={listening}
            maxLength={1500}
            rows={1}
            placeholder="Tell Genie what you’re craving…"
            value={text}
            onChange={(e) => set(e.target.value)}
            onKeyDown={(e) => {
              if (
                e.key === "Enter" &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing
              ) {
                e.preventDefault();
                submit();
              }
            }}
          />
          {streaming ? (
            <button aria-label="Stop response" onClick={stop}>
              <Square fill="currentColor" size={16} />
            </button>
          ) : (
            <button
              disabled={listening || shop.busy || !text.trim()}
              onClick={submit}
              aria-label="Send message"
            >
              <ArrowUp />
            </button>
          )}
        </div>
        <small>
          <ShieldCheck size={14} /> You’ll always review your order before it’s
          placed.
        </small>
      </footer>
    </>
  );
}
