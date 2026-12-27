import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { ApiError, call, type Diet, type GroupInfo, type GroupView, rupees } from "../api";
import { BackButton } from "../components/BackButton";
import { AllergenPicker, DIETS } from "../components/ProfileFields";
import { VegMark } from "../components/VegMark";
import { Wordmark } from "../components/Wordmark";
import { Field } from "./WelcomePage";

/** People who try the demo have no name of their own. */
const hostName = (group: GroupInfo) => (group.host_name === "Guest" ? "Your friend" : group.host_name);

/** Where friends land from a shared link. No account needed: they get a token for this group only. */
export function GroupPage() {
  const { code = "" } = useParams();
  const key = `twiggy-guest-${code}`;
  const [token, setToken] = useState(() => localStorage.getItem(key) ?? "");
  const [info, setInfo] = useState<GroupInfo | null>(null);
  const [view, setView] = useState<GroupView | null>(null);
  const [problem, setProblem] = useState("");
  const [ended, setEnded] = useState(false);

  const fail = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.code === "GROUP_CLOSED") setEnded(true);
      else if (error instanceof ApiError && error.code === "NOT_A_GUEST") {
        localStorage.removeItem(key);
        setToken("");
      } else setProblem(error instanceof ApiError ? error.message : "That didn’t go through. Try again.");
    },
    [key],
  );

  useEffect(() => {
    if (!token) call<GroupInfo>("GET", `/groups/${code}`).then(setInfo, fail);
  }, [code, token, fail]);

  useEffect(() => {
    if (!token || ended) return;
    const load = () =>
      call<GroupView>("GET", `/groups/${code}/menu`, undefined, { "X-Guest-Token": token }).then(
        (next) => {
          setView(next);
          setProblem(""); // a later poll can recover, so an old warning must not stick
        },
        fail,
      );
    void load();
    const timer = setInterval(load, 5000); // to see what the others add
    return () => clearInterval(timer);
  }, [code, token, ended, fail]);

  const join = async (event: FormEvent<HTMLFormElement>, allergens: string[]) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setProblem("");
    try {
      const body = { name: form.get("name"), diet: form.get("diet") as Diet, allergens };
      const access = await call<{ guest_token: string }>("POST", `/groups/${code}/guests`, body);
      localStorage.setItem(key, access.guest_token);
      setToken(access.guest_token);
    } catch (error) {
      fail(error);
    }
  };
  const setItem = (dish_id: string, quantity: number) => {
    setProblem("");
    call<GroupView>("PUT", `/groups/${code}/items`, { dish_id, quantity }, { "X-Guest-Token": token }).then(setView, fail);
  };

  return (
    <div className="app">
      <header className="bar bar-simple">
        <div className="bar-left">
          <BackButton fallback="/" />
          <Link to="/" aria-label="TwiggyGenie home" className="bar-brand">
            <Wordmark />
          </Link>
        </div>
      </header>
      <main className="page page-group">
        {!ended && !problem && !view && !info && <p role="status">Opening the group order…</p>}
        {ended ? (
          <>
            <h1>This group order has ended</h1>
            <p>The host placed the order or the invite expired. Ask them for a fresh link to add more.</p>
          </>
        ) : token ? (
          view && <GuestMenu view={view} onSet={setItem} />
        ) : (
          info && <JoinForm info={info} onJoin={join} />
        )}
        {problem && (
          <p className="warning" role="alert">
            {problem}
          </p>
        )}
      </main>
    </div>
  );
}

function JoinForm({ info, onJoin }: { info: GroupInfo; onJoin: (e: FormEvent<HTMLFormElement>, allergens: string[]) => void }) {
  const [allergens, setAllergens] = useState<string[]>([]);
  return (
    <>
      <h1>
        {hostName(info)} is ordering from {info.restaurant_name}
      </h1>
      <p>Add your own dishes. The menu shows only what suits both you and the host; {hostName(info)} places the order for everyone.</p>
      <form className="card" onSubmit={(e) => onJoin(e, allergens)}>
        <div className="fields">
          <Field label="Your name" name="name" maxLength={20} autoComplete="given-name" />
          <label className="field">
            <span>I eat</span>
            <select name="diet" defaultValue="veg">
              {DIETS.map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <AllergenPicker value={allergens} onChange={setAllergens} />
        <div className="actions">
          <button className="primary">See the menu</button>
        </div>
      </form>
    </>
  );
}

function GuestMenu({ view, onSet }: { view: GroupView; onSet: (dishId: string, quantity: number) => void }) {
  const mine = new Map(view.cart.filter((i) => i.added_by === view.you).map((i) => [i.dish_id, i.quantity]));
  const safe = view.dishes.filter((d) => d.allowed);
  const hidden = view.dishes.length - safe.length;
  return (
    <>
      <h1>{view.group.restaurant_name}</h1>
      <p>
        {safe.length} of {view.dishes.length} dishes suit both of you. {hidden ? "The rest clash with a diet or allergy." : "Nothing is hidden."}
      </p>
      <ul className="lines menu card">
        {safe.map((dish) => {
          const quantity = mine.get(dish.dish_id) ?? 0;
          return (
            <li key={dish.dish_id}>
              <VegMark type={dish.veg_type} />
              <strong>{dish.name}</strong>
              <span className="price">{rupees(dish.price)}</span>
              <span className="amount">
                {quantity > 0 && (
                  <>
                    <button type="button" aria-label={`One less ${dish.name}`} onClick={() => onSet(dish.dish_id, quantity - 1)}>
                      −
                    </button>
                    <span>{quantity}</span>
                  </>
                )}
                <button type="button" aria-label={`Add ${dish.name}`} disabled={quantity >= 10} onClick={() => onSet(dish.dish_id, quantity + 1)}>
                  +
                </button>
              </span>
            </li>
          );
        })}
      </ul>
      <section className="slip" aria-label="Everyone's order">
        <h2>Everyone's order</h2>
        {view.cart.length === 0 ? (
          <p>Nothing here yet — add a dish to get started.</p>
        ) : (
          <ul className="lines">
            {view.cart.map((i) => (
              <li key={`${i.dish_id}-${i.added_by}`}>
                <VegMark type={i.veg_type} />
                <span>
                  <strong>
                    {i.quantity} × {i.name}
                  </strong>{" "}
                  <span className="by">for {i.added_by || hostName(view.group)}</span>
                </span>
                <span className="price">{rupees(i.line_total)}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="total">
          <span>Total</span>
          <strong>{rupees(view.total)}</strong>
        </p>
      </section>
    </>
  );
}
