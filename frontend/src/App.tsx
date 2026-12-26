import { useState, useEffect, useSyncExternalStore } from "react";
import { Routes, Route, Link, Navigate, useLocation } from "react-router";
import { BackendReady } from "./BackendReady";
import { Eye, EyeOff, ArrowRight, ShieldCheck } from "lucide-react";
import { api, explain, session, setToken } from "./session";
import { StatusPage } from "./Status";
import { Brand, Bowl } from "./Art";
import { lazy, Suspense } from "react";
const Workspace = lazy(() =>
  import("./Workspace").then((m) => ({ default: m.Workspace })),
);
import { cities, diets, allergens, pretty, type Profile } from "./types";

export function profileFields(data: FormData): Profile {
  const lat = String(data.get("lat")),
    lng = String(data.get("lng"));
  if (Boolean(lat) !== Boolean(lng))
    throw Error("Enter both coordinates or leave both blank.");
  return {
    address: String(data.get("address")).trim() || null,
    city: String(data.get("city")),
    diet: String(data.get("diet")),
    allergens: data.getAll("allergens").map(String),
    default_budget_paise: data.get("budget")
      ? Math.round(Number(data.get("budget")) * 100)
      : null,
    pin: lat ? { lat: Number(lat), lng: Number(lng) } : null,
  };
}

export function Preferences({ profile }: { profile?: Profile }) {
  const [pin, setPin] = useState(profile?.pin);
  return (
    <>
      <div className="pair">
        <label>
          City
          <select
            name="city"
            required
            defaultValue={profile?.city || ""}
            onChange={() => setPin(null)}
          >
            <option value="" disabled>
              Select city
            </option>
            {cities.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <label>
          Diet
          <select name="diet" required defaultValue={profile?.diet || ""}>
            <option value="" disabled>
              Select diet
            </option>
            {Object.entries(diets).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Delivery address
        <input
          name="address"
          required
          maxLength={500}
          pattern=".*\S.*"
          placeholder="Flat, street, area"
          defaultValue={profile?.address ?? ""}
          onChange={() => setPin(null)}
        />
      </label>
      <details open={!!profile?.pin}>
        <summary>Delivery pin · optional</summary>
        <p className="muted">
          Without a pin we estimate travel from your city’s centre. Re-enter the
          pin after changing address.
        </p>
        <div className="pair" key={JSON.stringify(pin)}>
          {(["lat", "lng"] as const).map((k, i) => (
            <label key={k}>
              {i ? "Longitude" : "Latitude"}
              <input
                type="number"
                name={k}
                min={i ? -180 : -90}
                max={i ? 180 : 90}
                step="any"
                defaultValue={pin?.[k] ?? ""}
              />
            </label>
          ))}
        </div>
      </details>
      <fieldset>
        <legend>
          <ShieldCheck size={17} /> Allergen exclusions
        </legend>
        <p className="muted">
          Diet and exclusions are safety rules. Labels cannot rule out
          cross-contact.
        </p>
        <div className="chips">
          {allergens.map((x) => (
            <label key={x}>
              <input
                type="checkbox"
                name="allergens"
                value={x}
                defaultChecked={profile?.allergens.includes(x)}
              />
              {pretty(x)}
            </label>
          ))}
        </div>
      </fieldset>
      <label>
        Preferred budget (₹) · optional
        <input
          type="number"
          name="budget"
          step=".01"
          max="10000000"
          min="0"
          defaultValue={
            profile?.default_budget_paise != null
              ? profile.default_budget_paise / 100
              : ""
          }
          placeholder="Per meal"
        />
      </label>
      <p className="muted">
        A preference only. Set a hard spending limit in your cart.
      </p>
    </>
  );
}

function Auth({ signup, expired }: { signup: boolean; expired: boolean }) {
  const [error, fail] = useState(""),
    [waiting, wait] = useState(false),
    [visible, show] = useState(false);
  return (
    <main className="auth">
      <section className="poster">
        <Brand />
        <div>
          <Bowl />
          <h1>
            Good food,
            <br />
            just a chat away.
          </h1>
          <p>
            Tell Genie what you’re craving. We’ll check the menu against your
            diet, budget and delivery time.
          </p>
        </div>
        <small>Made for hungry people.</small>
      </section>
      <section className="authForm">
        <form
          className="form"
          onSubmit={async (event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const password = String(data.get("password"));
            try {
              fail("");
              wait(true);
              if (signup && password.trim().length < 12)
                throw Error("Use at least 12 characters for your password.");
              const result = await api<{ token: string }>(
                signup ? "/auth/signup" : "/auth/login",
                {
                  email: data.get("email"),
                  password,
                  ...(signup ? { profile: profileFields(data) } : {}),
                },
              );
              setToken(result.token);
            } catch (e) {
              fail(explain(e));
            } finally {
              wait(false);
            }
          }}
        >
          <div className="mobile">
            <Brand />
          </div>
          <h1>{signup ? "Create your account" : "Welcome back"}</h1>
          <p className="muted">
            {signup
              ? "Set your delivery and food preferences."
              : "Sign in to continue ordering with Genie."}
          </p>
          {expired && (
            <p role="alert">Your session expired. Please sign in again.</p>
          )}
          <label>
            Email
            <input
              name="email"
              type="email"
              placeholder="you@example.com"
              maxLength={254}
              autoComplete="email"
              required
            />
          </label>
          <label>
            Password
            <span className="password">
              <input
                name="password"
                type={visible ? "text" : "password"}
                autoComplete={signup ? "new-password" : "current-password"}
                minLength={signup ? 12 : 1}
                maxLength={128}
                required
                placeholder={
                  signup ? "At least 12 characters" : "Your password"
                }
              />
              <button
                type="button"
                aria-label={visible ? "Hide password" : "Show password"}
                onClick={() => show(!visible)}
              >
                {visible ? <EyeOff /> : <Eye />}
              </button>
            </span>
          </label>
          {signup && <Preferences />}
          {error && <p role="alert">{error}</p>}
          <button className="primary" disabled={waiting}>
            {waiting ? "Please wait…" : signup ? "Create account" : "Sign in"}
            <ArrowRight />
          </button>
          <p className="centered">
            {signup ? "Already a member?" : "New to Twiggy?"}{" "}
            <Link to={signup ? "/login" : "/signup"}>
              {signup ? "Sign in" : "Create account"}
            </Link>
          </p>
        </form>
      </section>
    </main>
  );
}
function subscribe(fn: () => void) {
  window.addEventListener("session", fn);
  return () => window.removeEventListener("session", fn);
}
export function App() {
  const { pathname } = useLocation();
  const signed = useSyncExternalStore(subscribe, session);
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    const expire = () => setExpired(true);
    const reset = () => setExpired(false);
    window.addEventListener("expired", expire);
    window.addEventListener("session", reset);
    return () => {
      window.removeEventListener("expired", expire);
      window.removeEventListener("session", reset);
    };
  }, []);
  const routes = (
    <Routes>
      <Route
        path="/status"
        element={
          <div className="page">
            <Link to="/">Twiggy</Link>
            <StatusPage />
          </div>
        }
      />
      {["login", "signup"].map((path) => (
        <Route
          key={path}
          path={"/" + path}
          element={
            signed ? (
              <Navigate replace to="/" />
            ) : (
              <Auth key={path} signup={path === "signup"} expired={expired} />
            )
          }
        />
      ))}
      <Route
        path="*"
        element={
          signed ? (
            <Suspense fallback={<p role="status">Loading Twiggy...</p>}>
              <Workspace />
            </Suspense>
          ) : (
            <Navigate replace to="/login" />
          )
        }
      />
    </Routes>
  );
  return pathname === "/status" ? (
    routes
  ) : (
    <BackendReady>{routes}</BackendReady>
  );
}
