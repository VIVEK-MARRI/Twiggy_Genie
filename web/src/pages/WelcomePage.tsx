import { type FormEvent, useState } from "react";
import { Link, useLocation } from "react-router";
import { ApiError, call, type Diet, type Profile, rupees } from "../api";
import { BackButton } from "../components/BackButton";
import { Icon } from "../components/Icon";
import { AllergenPicker, CITIES, DIETS, plain } from "../components/ProfileFields";
import { Wordmark } from "../components/Wordmark";

type Mode = "try" | "signup" | "login";

/** What the visitor was about to do, carried through sign in: a first message, or a page to open. */
export interface Intent {
  say?: string;
  next?: string;
}

const TITLES: Record<Mode, string> = {
  try: "Tell Genie how you eat",
  signup: "Create your account",
  login: "Welcome back",
};

/** The profile is written as a sentence, because it is the one thing Genie must know before it helps. */
export function WelcomePage({ mode, onReady }: { mode: Mode; onReady: (profile: Profile) => void }) {
  const intent = useLocation().state as Intent | null;
  const [diet, setDiet] = useState<Diet>("veg");
  const [city, setCity] = useState("Bengaluru");
  const [budget, setBudget] = useState("500");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const taste = { diet, city, allergens };
    const default_budget = Number(budget) || null;
    setBusy(true);
    setError("");
    try {
      if (mode === "login") {
        onReady(await call("POST", "/auth/login", { email: form.get("email"), password: form.get("password") }));
      } else if (mode === "signup") {
        const account = Object.fromEntries(["name", "email", "password", "address"].map((k) => [k, form.get(k)]));
        onReady(await call("POST", "/auth/signup", { ...account, ...taste, default_budget }));
      } else {
        onReady(await call("POST", "/auth/demo", { ...taste, budget: default_budget }));
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "That didn’t go through. Try again.");
      setBusy(false);
    }
  };

  return (
    <div className="welcome" data-mode={mode}>
      <main>
        <header>
          <div className="welcome-head-left">
            <BackButton fallback="/" />
            <Link to="/" aria-label="TwiggyGenie home">
              <Wordmark />
            </Link>
          </div>
          <Link to={mode === "login" ? "/signup" : "/login"} state={intent} replace className="quiet">
            {mode === "login" ? "Create an account" : "Log in"}
          </Link>
        </header>
        <form onSubmit={submit} key={mode}>
          <h1>{TITLES[mode]}</h1>
          {intent?.say && <p className="asked">We’ll start with “{intent.say}”</p>}
          {mode !== "login" && (
            <>
              <p className="sentence">
                I eat{" "}
                <select aria-label="Diet" value={diet} onChange={(e) => setDiet(e.target.value as Diet)}>
                  {DIETS.map((d) => (
                    <option key={d.value} value={d.value}>
                      {d.food}
                    </option>
                  ))}
                </select>{" "}
                food in{" "}
                <select aria-label="City" value={city} onChange={(e) => setCity(e.target.value)}>
                  {CITIES.map((c) => (
                    <option key={c}>{c}</option>
                  ))}
                </select>{" "}
                and like to keep each order under{" "}
                <span className="money">
                  ₹
                  <input aria-label="Usual budget in rupees" inputMode="numeric" value={budget} size={Math.max(3, budget.length)} onChange={(e) => setBudget(e.target.value.replace(/\D/g, "").slice(0, 6))} />
                </span>
                .
              </p>
              <AllergenPicker value={allergens} onChange={setAllergens} />
            </>
          )}
          {mode === "signup" && (
            <div className="fields">
              <Field label="Your name" name="name" autoComplete="name" />
              <Field label="Delivery address" name="address" autoComplete="street-address" minLength={3} />
            </div>
          )}
          {mode !== "try" && (
            <div className="fields">
              <Field label="Email" name="email" type="email" autoComplete="email" />
              <Field label="Password" name="password" type="password" minLength={8} autoComplete={mode === "login" ? "current-password" : "new-password"} />
            </div>
          )}
          {error && (
            <p className="warning" role="alert">
              {error}
            </p>
          )}
          <div className="actions">
            <button className="primary" disabled={busy}>
              {mode === "login" ? "Log in" : mode === "signup" ? "Create account" : "Start ordering"}
            </button>
            <Link to={mode === "try" ? "/signup" : "/start"} state={intent} replace className="quiet">
              {mode === "try" ? "Create an account instead" : "Try it without an account"}
            </Link>
          </div>
          <p className="note">This is a demo with made-up restaurants and a synthetic menu. No real food is ordered and nothing is charged.</p>
        </form>
      </main>
      <aside className="welcome-side" aria-label="Rules Genie will follow">
        <div className="welcome-ticket">
          <section className="slip">
            <h2>{mode === "login" ? "Saved with your account" : "What Genie will remember"}</h2>
            <ul className="rules">
              {(mode === "login"
                ? ["Your diet and allergies", "Your delivery address and budget", "Go-to orders you can repeat in a line"]
                : [
                    diet === "nonveg" ? "Any kind of food" : `Only ${DIETS.find((d) => d.value === diet)?.food} food`,
                    allergens.length ? `No ${allergens.map(plain).join(", no ")}` : "No allergies on file",
                    `Kitchens that deliver in ${city}`,
                    Number(budget) ? `Asks again above ${rupees(Math.min(Number(budget), 2000))}` : "Asks again above ₹2,000",
                  ]
              ).map((rule) => (
                <li key={rule}>
                  <Icon name="check" /> {rule}
                </li>
              ))}
            </ul>
            <p className="muted">Nothing is ordered until you say yes.</p>
          </section>
        </div>
      </aside>
    </div>
  );
}

export function Field({ label, ...input }: { label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="field">
      <span>{label}</span>
      <input required {...input} />
    </label>
  );
}
