import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useLocation } from "react-router";
import {
  LogOut,
  MapPin,
  Menu,
  MessageSquare,
  PanelLeft,
  Plus,
  ReceiptText,
  Search,
  ShoppingBag,
  Sparkles,
  Trash2,
  UserRound,
  X,
} from "lucide-react";
import { Brand } from "./Art";
import { Preferences, profileFields } from "./App";
import { Basket, type Edit } from "./Cart";
import { Chat } from "./Chat";
import { Browse } from "./Browse";
import { Orders, Track } from "./Orders";
import { api, explain, setToken, stream } from "./session";
import {
  date,
  pretty,
  type Cart,
  type Detail,
  type Message,
  type Preview,
  type Profile,
  type Thread,
} from "./types";

function matches(preview: Preview | undefined, c: Cart) {
  return (
    preview?.cart.cart_id === c.cart_id &&
    preview.cart.version === c.version &&
    preview.total_paise === c.total_paise &&
    !c.violations.length
  );
}
function streamError(code: string) {
  if (code === "PROVIDER_UNAVAILABLE")
    return "Genie’s language service is unavailable. You can still browse restaurants, edit your cart and review an order.";
  if (code === "CONFIRMATION_EXPIRED" || code === "CART_CHANGED")
    return "This preview is no longer valid. Review your cart again.";
  return pretty(code);
}
export function Workspace() {
  const go = useNavigate(),
    path = useLocation().pathname;
  const [drawer, open] = useState(""),
    [collapsed, collapse] = useState(false);
  const [email, emailSet] = useState(""),
    [profile, profileSet] = useState<Profile>(),
    [cart, cartSet] = useState<Cart>();
  const [threads, list] = useState<Thread[]>([]),
    [id, select] = useState(""),
    [messages, show] = useState<Message[]>([]),
    [preview, offer] = useState<Preview>();
  const [busy, wait] = useState(false),
    [streaming, progress] = useState(false),
    [error, fail] = useState(""),
    [notice, note] = useState(""),
    [retry, again] = useState("");
  const active = useRef<AbortController | null>(null),
    lock = useRef(false),
    revision = useRef(0);
  const count = cart?.items.reduce((s, i) => s + i.quantity, 0) ?? 0;
  const navigate = (url: string) => {
    open("");
    go(url);
  };
  const sync = useCallback((c: Cart) => {
    cartSet(c);
    offer((p) => (matches(p, c) ? p : undefined));
  }, []);
  const refresh = useCallback(async () => {
    const rev = ++revision.current;
    const data = await api<Cart>("/cart");
    if (rev === revision.current) sync(data);
  }, [sync]);
  useEffect(() => {
    const c = new AbortController();
    const get = <T,>(url: string) =>
      api<T>(url, undefined, undefined, c.signal);
    Promise.all([
      get<{ email: string }>("/auth/me"),
      get<Profile>("/profile"),
      get<Cart>("/cart"),
      get<Thread[]>("/conversations"),
    ])
      .then(([u, p, b, t]) => {
        if (!c.signal.aborted) {
          emailSet(u.email);
          profileSet(p);
          cartSet(b);
          list(t);
        }
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(explain(e));
      });
    const width = window.matchMedia("(max-width:760px)");
    function resize() {
      if (window.innerWidth > 1110 || !width.matches)
        open((old) =>
          window.innerWidth > 1110 || old === "navigation" ? "" : old,
        );
    }
    window.addEventListener("resize", resize);
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") open("");
    }
    function focus() {
      if (!lock.current) void refresh().catch((e) => fail(explain(e)));
    }
    window.addEventListener("keydown", key);
    window.addEventListener("focus", focus);
    return () => {
      window.removeEventListener("resize", resize);
      c.abort();
      active.current?.abort();
      window.removeEventListener("keydown", key);
      window.removeEventListener("focus", focus);
    };
  }, [refresh]);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => note(""), 3000);
    return () => clearTimeout(t);
  }, [notice]);
  async function run(work: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    revision.current++;
    wait(true);
    fail("");
    note("");
    try {
      await work();
    } catch (e) {
      fail(explain(e));
    } finally {
      lock.current = false;
      wait(false);
    }
  }
  const [sessionKey, resetDraft] = useState(0);
  function reset() {
    resetDraft((k) => k + 1);
    select("");
    show([]);
    offer(undefined);
    again("");
    fail("");
    navigate("/");
  }
  function load(key: string) {
    void run(async () => {
      const [thread, current] = await Promise.all([
        api<Detail>("/conversations/" + key),
        api<Cart>("/cart"),
      ]);
      resetDraft((k) => k + 1);
      select(key);
      show(thread.history);
      again("");
      cartSet(current);
      const p = thread.context.preview;
      offer(matches(p, current) ? p : undefined);
      navigate("/");
    });
  }
  const edit: Edit = (data, limits) =>
    void run(async () => {
      if (!cart) return;
      offer(undefined);
      try {
        const result = await api<Cart>(
          limits ? "/cart/limits" : "/cart/items",
          {
            ...data,
            expected_version: cart.version,
            ...(limits ? {} : { request_id: crypto.randomUUID() }),
          },
        );
        sync(result);
        note(limits ? "Cart limit updated" : "Cart updated");
      } catch (e) {
        await refresh();
        throw e;
      }
    });
  const shop = {
    busy,
    add: (dish_id: string) => edit({ dish_id, quantity: 1 }),
  };
  function turn(message: string, action?: "approve" | "reject") {
    void run(async () => {
      if (action && !preview) return;
      let key = id;
      if (!key) {
        const created = await api<Thread>("/conversations", undefined, "POST");
        key = created.id;
        select(key);
        list((t) => [{ ...created, title: message }, ...t]);
      }
      const controller = new AbortController();
      active.current = controller;
      const before: Message[] = [
        ...messages,
        { role: "user", text: action ?? message },
      ];
      let reply: Message = { role: "assistant", text: "", trace: [] };
      function update(patch: Partial<Message>) {
        reply = { ...reply, ...patch };
        show([...before, reply]);
      }
      update({});
      progress(true);
      offer(undefined);
      again("");
      let pending: Preview | undefined, staged: Cart | undefined;
      try {
        await stream(
          action ? "/conversations/" + key + "/confirm" : "/chat",
          action
            ? { challenge: preview!.challenge, action }
            : {
                conversation_id: key,
                message,
                utc_offset_minutes: -new Date().getTimezoneOffset(),
              },
          controller.signal,
          (event) => {
            switch (event.type) {
              case "message_start":
                if (event.conversation_id !== key)
                  throw Error("Conversation mismatch");
                break;
              case "text_delta":
                update({ text: reply.text + event.text });
                break;
              case "tool_call_start":
                update({ trace: [...reply.trace!, event] });
                break;
              case "tool_call_result":
                update({
                  trace: reply.trace!.map((t) =>
                    t.tool === event.tool && t.status === "running" ? event : t,
                  ),
                });
                break;
              case "recommendations":
                update({ results: event });
                break;
              case "cart_updated":
                staged = event.cart;
                sync(staged);
                break;
              case "confirmation_required":
                pending = event;
                break;
              case "order_placed":
              case "order_status_updated":
                update({ order: event.order });
                break;
              case "error":
                fail(streamError(event.code));
                if (!action && !staged) again(message);
                break;
            }
          },
        );
        const current = await api<Cart>("/cart");
        sync(current);
        if (pending && matches(pending, current)) offer(pending);
      } catch (e) {
        const reason = controller.signal.aborted
          ? "Response stopped. Check your cart and orders before trying again."
          : explain(e);
        fail(reason);
        update({
          text: reply.text || reason,
          trace: reply.trace?.filter((t) => t.status !== "running"),
        });
        if (!action && !staged && !reply.order) again(message);
        await refresh();
      } finally {
        active.current = null;
        progress(false);
      }
    });
  }
  function review() {
    navigate("/");
    if (preview)
      requestAnimationFrame(() =>
        document.querySelector("#approval")?.scrollIntoView(),
      );
    else turn("Preview order");
  }
  const title =
    path === "/browse"
      ? "Explore"
      : path === "/profile"
        ? "Profile"
        : path.startsWith("/orders")
          ? "Orders"
          : "Genie";
  if (!profile)
    return (
      <div className="page">
        <Brand />
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button className="secondary" onClick={() => location.reload()}>
              Retry
            </button>
            <button onClick={() => setToken(null)}>Sign out</button>
          </>
        ) : (
          <p role="status">Preparing your workspace…</p>
        )}
      </div>
    );
  return (
    <div className={"workspace " + (collapsed ? "collapsed " : "") + drawer}>
      {drawer && (
        <button
          className="scrim"
          onClick={() => open("")}
          aria-label="Dismiss drawer"
        />
      )}
      <aside className="rail" inert={drawer === "shopping"}>
        <div className="row">
          <Link to="/" onClick={() => open("")}>
            <Brand />
          </Link>
          <button
            aria-label="Collapse sidebar"
            className="desktop"
            onClick={() => collapse(!collapsed)}
          >
            <PanelLeft />
          </button>
          <button
            className="mobile"
            aria-label="Close navigation"
            onClick={() => open("")}
          >
            <X />
          </button>
        </div>
        <button
          className="primary"
          title="New chat"
          disabled={busy}
          onClick={reset}
        >
          <Plus />
          <span>New chat</span>
        </button>
        <nav>
          {(
            [
              ["/", "Genie", Sparkles],
              ["/browse", "Explore", Search],
              ["/orders", "Orders", ReceiptText],
            ] as const
          ).map(([href, name, Icon]) => (
            <Link
              key={href}
              title={name}
              to={href}
              onClick={() => open("")}
              className={title === name ? "active" : ""}
            >
              <Icon />
              <span>{name}</span>
            </Link>
          ))}
        </nav>
        <div className="history">
          <small>Recent chats</small>
          {!threads.length && <p>New conversations will appear here.</p>}
          {threads.map((t) => (
            <div
              className={"row " + (t.id === id ? "selected" : "")}
              key={t.id}
            >
              <button disabled={busy} onClick={() => load(t.id)}>
                <MessageSquare size={15} />
                <span>{t.title || date(t.created_at)}</span>
              </button>
              <button
                aria-label="Delete chat"
                disabled={busy}
                onClick={() => {
                  if (
                    confirm("Delete this chat? Your cart and orders will stay.")
                  )
                    void run(async () => {
                      await api("/conversations/" + t.id, undefined, "DELETE");
                      list(threads.filter((x) => x.id !== t.id));
                      if (id === t.id) reset();
                    });
                }}
              >
                <Trash2 size={14} />
              </button>
            </div>
          ))}
        </div>
        <div className="account">
          <Link
            to="/profile"
            title="Profile & settings"
            onClick={() => open("")}
          >
            <UserRound />
            <span>
              Profile & settings<small>{email}</small>
            </span>
          </Link>
          <button
            aria-label="Sign out"
            title="Sign out"
            onClick={() => setToken(null)}
          >
            <LogOut />
          </button>
        </div>
      </aside>
      <main className="center" inert={!!drawer}>
        <header>
          <button
            className="mobile"
            onClick={() => open("navigation")}
            aria-label="Open navigation"
          >
            <Menu />
          </button>
          <h2>
            {title === "Genie" && <Sparkles className="orange" />}
            {title}
          </h2>
          <button className="city" onClick={() => navigate("/profile")}>
            <MapPin size={16} />
            {profile.city}
          </button>
          <button
            className="smallScreen"
            onClick={() => open("shopping")}
            aria-label="Open cart"
          >
            <ShoppingBag />
            <b>{count}</b>
          </button>
        </header>
        {(error || notice) && (
          <div
            className={"banner " + (error ? "bad" : "")}
            role={error ? "alert" : "status"}
          >
            {error || notice}
            <button
              aria-label="Dismiss"
              onClick={() => {
                note("");
                fail("");
              }}
            >
              <X size={16} />
            </button>
          </div>
        )}
        {path === "/" ? (
          <Chat
            key={sessionKey}
            messages={messages}
            shop={shop}
            send={turn}
            stop={() => active.current?.abort()}
            preview={preview}
            confirmAction={(a) => turn("", a)}
            streaming={streaming}
            retry={retry}
          />
        ) : (
          <div className="scroll" key={path}>
            {path === "/profile" ? (
              <form
                className="form page"
                onSubmit={(e) => {
                  e.preventDefault();
                  const data = new FormData(e.currentTarget);
                  void run(async () => {
                    offer(undefined);
                    profileSet(
                      await api<Profile>(
                        "/profile",
                        profileFields(data),
                        "PATCH",
                      ),
                    );
                    await refresh();
                    note("Profile saved");
                  });
                }}
              >
                <h1>Profile & settings</h1>
                <p>{email}</p>
                <Preferences key={JSON.stringify(profile)} profile={profile} />
                <button className="primary" disabled={busy}>
                  Save profile
                </button>
                <Link to="/status">Service health</Link>
              </form>
            ) : path === "/browse" ? (
              <Browse shop={shop} version={cart?.version} />
            ) : path === "/orders" ? (
              <Orders />
            ) : /^\/orders\/[a-f0-9-]{36}$/.test(path) ? (
              <Track id={path.slice(8)} />
            ) : (
              <Link to="/">Back to Genie</Link>
            )}
          </div>
        )}
      </main>
      <aside className="cart" inert={drawer === "navigation"}>
        <Basket
          cart={cart}
          busy={busy}
          preview={preview}
          edit={edit}
          review={review}
          browse={() => navigate("/browse")}
          refresh={() => void run(refresh)}
          close={() => open("")}
        />
      </aside>
    </div>
  );
}
