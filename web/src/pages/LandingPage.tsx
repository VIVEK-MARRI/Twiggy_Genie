import { type FormEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import type { Diet } from "../api";
import { rupees } from "../api";
import { Bonus } from "../components/Bonus";
import { HeroDemo } from "../components/HeroDemo";
import { Icon } from "../components/Icon";
import { ALLERGENS, DIETS, plain } from "../components/ProfileFields";
import { VegMark } from "../components/VegMark";
import { Wordmark } from "../components/Wordmark";
import "../landing.css";

/** What logged-out visitors see. Every dish, price and rule on it comes from the real dataset and code. */
export function LandingPage({ problem }: { problem: string }) {
  return (
    <div className="landing">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <Header />
      <main id="main">
        {problem && (
          <p className="warning landing-problem" role="alert">
            {problem}
          </p>
        )}
        <Hero />
        <HowItWorks />
        <Safety />
        <MoreWays />
        <Assistants />
      </main>
      <footer className="close">
        <div className="wrap">
          <h2>What do you feel like eating?</h2>
          <div className="close-actions">
            <Link className="button button-light" to="/start">
              Start ordering
            </Link>
            <Link className="button button-line" to="/signup">
              Create an account
            </Link>
          </div>
          <div className="foot">
            <Wordmark />
            <p>A demo with made-up restaurants. No real food is ordered and nothing is charged.</p>
            <nav aria-label="Footer">
              <a href="#order">How it works</a>
              <a href="#safety">Food safety</a>
              <Link to="/login">Log in</Link>
            </nav>
          </div>
        </div>
      </footer>
    </div>
  );
}

function Header() {
  const [scrolled, setScrolled] = useState(false);
  useEffect(() => {
    const check = () => setScrolled(window.scrollY > 24);
    check();
    window.addEventListener("scroll", check, { passive: true });
    return () => window.removeEventListener("scroll", check);
  }, []);
  return (
    <header className="top" data-scrolled={scrolled}>
      <div className="wrap">
        <a href="#main" aria-label="Twiggy Genie, top of page">
          <Wordmark />
        </a>
        <nav aria-label="Main">
          <a href="#order">How it works</a>
          <a href="#safety">Food safety</a>
          <a href="#ways">Group and voice</a>
          <a href="#assistants">AI assistants</a>
        </nav>
        <div className="top-actions">
          <Link to="/login" className="top-login">
            Log in
          </Link>
          <Link to="/start" className="button">
            Start ordering
          </Link>
        </div>
      </div>
    </header>
  );
}

const EXAMPLES = ["Something light in 30 minutes", "Do masala dosa bhej do", "Paneer, but not too spicy"];

function Hero() {
  const navigate = useNavigate();
  const start = (say: string) => navigate("/start", { state: say ? { say } : null });
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    start(String(new FormData(event.currentTarget).get("say") ?? "").trim());
  };
  return (
    <section className="hero">
      <div className="wrap">
        <div className="hero-text">
          <h1>Order food from any AI assistant.</h1>
          <p className="lead">
            Tell Genie what you’re craving. It searches menus across six Indian cities, respects your diet and allergies, and places the order when you say yes.
          </p>
          <form className="ask" onSubmit={submit}>
            <input name="say" aria-label="What do you feel like eating?" placeholder="Masala dosa for two" maxLength={300} autoComplete="off" />
            <button className="button">Start ordering</button>
          </form>
          <ul className="examples" aria-label="Examples to try">
            {EXAMPLES.map((text) => (
              <li key={text}>
                <button type="button" onClick={() => start(text)}>
                  {text}
                </button>
              </li>
            ))}
          </ul>
        </div>
        <HeroDemo />
      </div>
    </section>
  );
}

const STEPS = [
  { title: "You ask in your own words", text: "Type or speak, in English or Hinglish. A dish, a mood, a budget or a time limit is enough to start." },
  { title: "Genie searches in the open", text: "Each search, menu and cart change shows up as a line in the chat. Open one to see exactly what was called." },
  { title: "You check the full bill", text: "The dishes, total, address and arrival time come first. If the cart changes, Genie shows you the new bill." },
  { title: "You say yes and follow it home", text: "The order goes to the kitchen, and its progress reaches the same chat until it is delivered." },
];

function HowItWorks() {
  const [active, setActive] = useState(0);
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    // The step nearest the middle of the screen decides what the panel shows.
    const watcher = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) if (entry.isIntersecting) setActive(Number((entry.target as HTMLElement).dataset.step));
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    for (const item of list.current?.children ?? []) watcher.observe(item);
    return () => watcher.disconnect();
  }, []);
  return (
    <section className="how" id="order">
      <div className="wrap">
        <h2>How an order works</h2>
        <div className="how-grid">
          <ol ref={list}>
            {STEPS.map((step, i) => (
              <li key={step.title} data-step={i} data-active={active === i}>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
                <div className="how-inline">
                  <Scene upTo={i} only />
                </div>
              </li>
            ))}
          </ol>
          <div className="how-panel" aria-hidden="true">
            <Scene upTo={active} />
          </div>
        </div>
      </div>
    </section>
  );
}

/** One conversation, revealed step by step. `only` shows a single step, for phones. */
function Scene({ upTo, only = false }: { upTo: number; only?: boolean }) {
  const parts = [
    <p className="you">Masala dosa for two, under 600</p>,
    <ol className="scene-trace">
      <li>Searched “masala dosa”, veg, under ₹600</li>
      <li>Added a dish to your cart</li>
      <li>Checked the total, address and safety rules</li>
    </ol>,
    <div className="scene-bill">
      <strong>Sweet Corner 85</strong>
      <div>
        <VegMark type="veg" />
        <span>2 × Masala Dosa</span>
        <span>{rupees(544)}</span>
      </div>
      <p>To your address in Bengaluru, about 23 minutes. Shall I place it?</p>
    </div>,
    <>
      <p className="you">Yes</p>
      <p className="scene-update">Sweet Corner 85 is cooking your food</p>
    </>,
  ];
  return (
    <div className="scene">
      {parts.map((part, i) => (
        <div key={i} className="scene-part" data-shown={only ? i === upTo : i <= upTo}>
          {part}
        </div>
      ))}
    </div>
  );
}

interface Sample {
  name: string;
  price: number;
  type: "veg" | "egg" | "nonveg";
  jain: boolean;
  has: string[];
}
/** Rows copied from the Bengaluru menus in data/dishes.json. */
const SAMPLES: Sample[] = [
  { name: "Masala Dosa", price: 272, type: "veg", jain: false, has: [] },
  { name: "Idli Sambar", price: 286, type: "veg", jain: true, has: [] },
  { name: "Lemon Rice", price: 272, type: "veg", jain: true, has: ["peanut"] },
  { name: "Paneer Butter Masala", price: 272, type: "veg", jain: true, has: ["dairy"] },
  { name: "Chole Bhature", price: 409, type: "veg", jain: false, has: ["gluten"] },
  { name: "Schezwan Fried Rice", price: 286, type: "veg", jain: false, has: ["soy"] },
  { name: "Rasmalai", price: 148, type: "veg", jain: true, has: ["dairy", "tree_nut"] },
  { name: "Egg Fried Rice", price: 409, type: "egg", jain: false, has: ["egg", "soy"] },
  { name: "Rogan Josh", price: 184, type: "nonveg", jain: false, has: [] },
  { name: "Kung Pao Chicken", price: 343, type: "nonveg", jain: false, has: ["peanut", "soy"] },
];

function whyNot(dish: Sample, diet: Diet, avoid: string[]): string {
  if (diet !== "nonveg" && dish.type === "nonveg") return "has meat";
  if ((diet === "veg" || diet === "jain") && dish.type === "egg") return "has egg";
  if (diet === "jain" && !dish.jain) return "not Jain";
  const found = dish.has.filter((a) => avoid.includes(a));
  return found.length ? `has ${found.map(plain).join(" and ")}` : "";
}

function Safety() {
  const [diet, setDiet] = useState<Diet>("veg");
  const [avoid, setAvoid] = useState<string[]>(["peanut"]);
  const safe = SAMPLES.filter((d) => !whyNot(d, diet, avoid)).length;
  return (
    <section className="safety" id="safety">
      <div className="wrap">
        <div className="safety-text">
          <h2>Dishes you can't eat stay out of your cart</h2>
          <p className="lead">Pick what you eat and avoid. Twiggy runs this same check on every search, cart change and order.</p>
          <div className="segments" role="group" aria-label="What you eat">
            {DIETS.map((d) => (
              <button key={d.value} type="button" aria-pressed={diet === d.value} onClick={() => setDiet(d.value)}>
                {{ veg: "Vegetarian", jain: "Jain", eggetarian: "Veg and egg", nonveg: "Everything" }[d.value]}
              </button>
            ))}
          </div>
          <div className="avoid" role="group" aria-label="What you avoid">
            {ALLERGENS.filter((a) => a !== "shellfish").map((a) => {
              const on = avoid.includes(a);
              return (
                <button key={a} type="button" aria-pressed={on} onClick={() => setAvoid(on ? avoid.filter((x) => x !== a) : [...avoid, a])}>
                  <Icon name={on ? "close" : "check"} /> {plain(a)}
                </button>
              );
            })}
          </div>
        </div>
        <div className="menu-board">
          <p role="status">
            {safe} of {SAMPLES.length} dishes are safe for you
          </p>
          <ul>
            {SAMPLES.map((dish) => {
              const reason = whyNot(dish, diet, avoid);
              return (
                <li key={dish.name} data-blocked={reason !== ""}>
                  <VegMark type={dish.type} />
                  <span className="board-name">{dish.name}</span>
                  <span className="board-reason">{reason}</span>
                  <span className="board-price">{rupees(dish.price)}</span>
                </li>
              );
            })}
          </ul>
        </div>
        <ul className="promises">
          <li>
            <h3>Your yes places the order</h3>
            <p>The order step needs a one-time code that Twiggy creates only after showing you the bill.</p>
          </li>
          <li>
            <h3>Asks twice above ₹2,000</h3>
            <p>It asks again below that too, when the bill passes the budget in your profile.</p>
          </li>
          <li>
            <h3>Ignores tricks in menus</h3>
            <p>Some restaurants hide instructions for AI in their descriptions. Genie treats them as plain text.</p>
          </li>
        </ul>
      </div>
    </section>
  );
}

function MoreWays() {
  return (
    <section className="ways" id="ways">
      <div className="wrap">
        <h2>Group, voice and repeat orders</h2>
        <div className="ways-grid">
          <article className="way way-group">
            <div>
              <h3>
                Share one cart by link <Bonus what="group orders" />
              </h3>
              <p>Friends add their own dishes without an account. Each person sees only food that is safe for them and for you.</p>
            </div>
            <ul className="group-lines">
              {[
                ["2 × Masala Dosa", "you", 544],
                ["1 × Idli Sambar", "Riya", 409],
                ["1 × Lemon Rice", "Kabir", 272],
              ].map(([dish, who, price]) => (
                <li key={dish}>
                  <VegMark type="veg" />
                  <span>
                    <strong>{dish}</strong> for {who}
                  </span>
                  <span>{rupees(Number(price))}</span>
                </li>
              ))}
            </ul>
          </article>
          <article className="way way-voice">
            <div className="wave" aria-hidden="true">
              {[30, 62, 44, 88, 56, 100, 70, 40, 82, 52, 94, 60, 36, 74, 48, 28].map((height, i) => (
                <i key={i} style={{ height: `${height}%`, animationDelay: `${i * -140}ms` }} />
              ))}
            </div>
            <div>
              <h3>
                Speak in Hinglish <Bonus what="voice and Hinglish" />
              </h3>
              <p>“Do masala dosa bhej do, zyada teekha nahi.” Genie can read its answers aloud too.</p>
            </div>
          </article>
          <article className="way way-usual">
            <div className="scene">
              <p className="you">My usual, please</p>
              <p className="usual-reply">2 × Masala Dosa from Sweet Corner 85, {rupees(544)}. Shall I place it?</p>
            </div>
            <div>
              <h3>Remembers your usual</h3>
              <p>Past orders stay with your account, so a repeat takes one message.</p>
            </div>
          </article>
          <article className="way way-time">
            <div>
              <h3>
                Suggests by hour and weather <Bonus what="suggestions by time and weather" />
              </h3>
              <p>Dosas and idlis in the morning, spicy street food when it rains. Tap a suggestion to ask for it.</p>
            </div>
            <ul className="time-list">
              <li>
                <span>Morning</span> Idli Sambar
              </li>
              <li>
                <span>Rainy day</span> Vada Pav
              </li>
              <li>
                <span>Late night</span> Veg Manchurian
              </li>
            </ul>
          </article>
        </div>
      </div>
    </section>
  );
}

const CALLS = [
  { call: "search_restaurants", input: '{ "query": "masala dosa" }', out: "safe dishes only" },
  { call: "add_to_cart", input: '{ "dish_id": "D2101", "quantity": 2 }', out: "total 544" },
  { call: "place_order", input: '{ "confirmation_id": "guess" }', out: "CONFIRMATION_INVALID", refused: true },
  { call: "preview_order", input: "{}", out: "confirmation id, valid 10 minutes" },
  { call: "place_order", input: '{ "confirmation_id": "…" }', out: "PLACED" },
];

function Assistants() {
  return (
    <section className="assistants" id="assistants">
      <div className="wrap">
        <div>
          <h2>Order from Claude Desktop or Cursor</h2>
          <p className="lead">
            Twiggy is an MCP server with ten tools. Add it to your assistant with a personal token, and the same diet, allergy and
            confirmation rules apply there.
          </p>
          <Link className="button" to="/start" state={{ next: "/connect" }}>
            Connect an assistant
          </Link>
        </div>
        <ol className="calls">
          {CALLS.map((c, i) => (
            <li key={i} data-refused={c.refused}>
              <code>
                <b>{c.call}</b> {c.input}
              </code>
              <span>{c.out}</span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
