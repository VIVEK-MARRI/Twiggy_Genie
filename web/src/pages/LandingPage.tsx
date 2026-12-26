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
        <Ticker />
        <HowItWorks />
        <Safety />
        <MoreWays />
        <Assistants />
      </main>
      <footer className="close">
        <div className="wrap">
          <div className="close-card">
            <p className="kicker">Ready when you are</p>
            <h2>Say it. Genie orders it.</h2>
            <div className="close-actions">
              <Link className="button" to="/start">
                Start ordering <Icon name="arrow" />
              </Link>
              <Link className="button button-paper" to="/signup">
                Create an account
              </Link>
            </div>
          </div>
          <div className="foot">
            <Wordmark />
            <p>A demo with made-up restaurants and a synthetic menu. No real food is ordered and nothing is charged.</p>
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

const NAV_LINKS = [
  { href: "#order", label: "How it works" },
  { href: "#safety", label: "Food safety" },
  { href: "#ways", label: "Group & voice" },
  { href: "#assistants", label: "AI assistants" },
];

function Header() {
  const [scrolled, setScrolled] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => {
    const check = () => setScrolled(window.scrollY > 24);
    check();
    window.addEventListener("scroll", check, { passive: true });
    return () => window.removeEventListener("scroll", check);
  }, []);
  useEffect(() => {
    if (!menuOpen) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMenuOpen(false);
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [menuOpen]);
  const closeMenu = () => setMenuOpen(false);
  return (
    <header className="top" data-scrolled={scrolled} data-menu={menuOpen ? "open" : "closed"}>
      <div className="wrap">
        <a href="#main" aria-label="TwiggyGenie, top of page" onClick={closeMenu}>
          <Wordmark />
        </a>
        <nav aria-label="Main">
          {NAV_LINKS.map((link) => (
            <a key={link.href} href={link.href}>
              {link.label}
            </a>
          ))}
        </nav>
        <div className="top-actions">
          <Link to="/login" className="top-login" onClick={closeMenu}>
            Log in
          </Link>
          <Link to="/start" className="button" onClick={closeMenu}>
            Start ordering
          </Link>
          <button
            type="button"
            className="landing-menu-toggle"
            aria-label={menuOpen ? "Close menu" : "Open menu"}
            aria-expanded={menuOpen}
            aria-controls="landing-mobile-nav"
            onClick={() => setMenuOpen((open) => !open)}
          >
            <Icon name={menuOpen ? "close" : "menu"} />
          </button>
        </div>
      </div>
      <div className="landing-mobile-nav" id="landing-mobile-nav" data-open={menuOpen}>
        <nav aria-label="Mobile">
          {NAV_LINKS.map((link) => (
            <a key={link.href} href={link.href} onClick={closeMenu}>
              <span>{link.label}</span>
              <Icon name="chevron" />
            </a>
          ))}
        </nav>
        <div className="landing-mobile-actions">
          <Link to="/login" className="button button-paper" onClick={closeMenu}>
            Log in
          </Link>
          <Link to="/start" className="button" onClick={closeMenu}>
            Start ordering <Icon name="arrow" />
          </Link>
        </div>
      </div>
    </header>
  );
}

const EXAMPLES = [
  "Something light in 30 minutes",
  "Jain dinner under ₹400",
  "Do masala dosa bhej do",
  "Paneer, but not too spicy",
];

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
          <h1>
            <span className="hero-line">Great Indian food,</span>{" "}
            <span className="hero-line">
              ordered by <span className="hero-accent">AI.</span>
            </span>
          </h1>
          <p className="lead">
            Tell Genie what you’re craving — a dish, a mood, a budget, even a deadline. It searches menus across six Indian cities, leaves out
            anything that clashes with your diet or allergies, shows you the full bill, and places the order only when you say yes.
          </p>
          <form className="ask" onSubmit={submit}>
            <span className="ask-place" aria-hidden="true">
              <Icon name="pin" />
              <span>
                <small>Ordering in</small>
                <strong>6 Indian cities</strong>
              </span>
            </span>
            <span className="ask-divider" aria-hidden="true" />
            <span className="ask-search" aria-hidden="true">
              <Icon name="search" />
            </span>
            <input name="say" aria-label="What do you feel like eating?" placeholder="Masala dosa for two, no peanuts…" maxLength={300} autoComplete="off" />
            <button className="button" type="submit">
              Start ordering
              <Icon name="arrow" />
            </button>
          </form>
          <div className="examples-row">
            <span className="examples-label">Try</span>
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
          <p className="hero-note">A demo with made-up restaurants and a synthetic menu. Nothing is ordered or charged.</p>
        </div>
        <div className="hero-demo">
          <HeroDemo />
        </div>
      </div>
    </section>
  );
}

const STEPS = [
  { title: "You say what you feel like", text: "Type it or speak it, in English or Hinglish. A dish, a mood, a budget or a time limit is enough to get going." },
  { title: "Genie checks the menu in the open", text: "Every search, menu read and cart change appears as a line in the chat. Open any line to see the exact call and what came back." },
  { title: "You approve the full bill", text: "Dishes, total, delivery address and arrival time come first. Change the cart and Genie shows you the new bill before anything moves." },
  { title: "You say yes. Dinner follows.", text: "The order reaches the kitchen, and its progress lands in the same chat from cooking to your door." },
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
        <div className="section-head">
          <p className="kicker">01 — How it works</p>
          <h2>From craving to doorstep.</h2>
        </div>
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
            <div className="panel-head">
              <span className="panel-live" />
              <span>Kitchen pass</span>
              <span className="panel-step">
                Step {active + 1} of {STEPS.length}
              </span>
            </div>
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
    <p className="you">Masala dosa for two, veg, under ₹600, no peanuts</p>,
    <ol className="scene-trace">
      <li>Searched “masala dosa”, vegetarian, under ₹600</li>
      <li>Added 2 × Masala Dosa to your cart</li>
      <li>Checked the bill, address and allergy rules</li>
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

/** A scrolling menu strip of real sample dishes and prices. Decorative. */
function Ticker() {
  return (
    <div className="ticker" aria-hidden="true">
      <div className="ticker-track">
        {[0, 1].map((copy) => (
          <ul className="ticker-group" key={copy}>
            {SAMPLES.map((dish) => (
              <li key={`${copy}-${dish.name}`}>
                <VegMark type={dish.type} />
                <span>{dish.name}</span>
                <b>{rupees(dish.price)}</b>
              </li>
            ))}
          </ul>
        ))}
      </div>
    </div>
  );
}

function Safety() {
  const [diet, setDiet] = useState<Diet>("veg");
  const [avoid, setAvoid] = useState<string[]>(["peanut"]);
  const safe = SAMPLES.filter((d) => !whyNot(d, diet, avoid)).length;
  return (
    <section className="safety" id="safety">
      <div className="wrap">
        <div className="safety-text">
          <p className="kicker">02 — Food safety</p>
          <h2>What you can’t eat never reaches your cart.</h2>
          <p className="lead">Set your diet and allergies once. Every search, cart change and order runs the same checks in code — not just a polite request to the model.</p>
          <div className="segments" role="group" aria-label="What you eat">
            {DIETS.map((d) => (
              <button key={d.value} type="button" aria-pressed={diet === d.value} onClick={() => setDiet(d.value)}>
                {{ veg: "Vegetarian", jain: "Jain", eggetarian: "Veg & egg", nonveg: "Everything" }[d.value]}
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
            Safe for you: {safe} of {SAMPLES.length} dishes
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
            <p>Nothing is ordered until you say yes. Twiggy creates the one-time order code only after showing you the full bill.</p>
          </li>
          <li>
            <h3>A second look above ₹2,000</h3>
            <p>Bigger orders ask again, and so does any bill that crosses the usual budget you set.</p>
          </li>
          <li>
            <h3>Menu tricks stay plain text</h3>
            <p>If a restaurant hides instructions for AI in a dish description, Genie reads them as words on a menu — never as orders.</p>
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
        <div className="section-head">
          <p className="kicker">03 — More ways to order</p>
          <h2>One cart, many moods.</h2>
          <p className="lead">Order solo on a weeknight or gather the whole crew — Genie keeps everyone’s rules straight either way.</p>
        </div>
        <div className="ways-grid">
          <article className="way way-group">
            <div>
              <h3>
                Share one cart by link <Bonus what="group orders" />
              </h3>
              <p>Friends open a link and add their own dishes — no account needed. Everyone sees only what suits both them and you.</p>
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
              <p>“Do masala dosa bhej do, zyada teekha nahi.” Type or talk the way you would with a friend; Genie can read its replies aloud too.</p>
            </div>
          </article>
          <article className="way way-usual">
            <div className="scene">
              <p className="you">My usual, please</p>
              <p className="usual-reply">2 × Masala Dosa from Sweet Corner 85, {rupees(544)}. Shall I place it?</p>
            </div>
            <div>
              <h3>Your usual, one message away</h3>
              <p>Past orders stay on your account, so a repeat takes a single line — and a tweak takes one more.</p>
            </div>
          </article>
          <article className="way way-time">
            <div>
              <h3>
                A nudge for the hour and weather <Bonus what="suggestions by time and weather" />
              </h3>
              <p>Idlis make sense in the morning; vada pav begs for a rainy evening. Tap a suggestion to hand it straight to Genie.</p>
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
          <p className="kicker">04 — AI assistants</p>
          <h2>Plug Genie into your own AI assistant.</h2>
          <p className="lead">
            TwiggyGenie speaks MCP. Add it to Claude Desktop, Cursor or any compatible assistant with a personal token — same menus, same
            safety rules, same yes-before-ordering. Your cart on this page updates live.
          </p>
          <Link className="button" to="/start" state={{ next: "/connect" }}>
            Connect an assistant <Icon name="arrow" />
          </Link>
        </div>
        <div className="calls-card">
          <div className="calls-head">
            <span className="calls-live" />
            <span>twiggy-genie</span>
            <span>MCP · demo</span>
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
      </div>
    </section>
  );
}
