import { type CSSProperties, type PointerEvent, useCallback, useEffect, useRef, useState } from "react";
import { DEMO_DISHES, HOLD, LAST_STEP, PHASES, SCREEN_READER_SUMMARY, SEARCH_CITIES, type DishType } from "./demo-data";
import { Icon } from "./Icon";

const TRACK_PATH = "M 166 468 C 180 526 252 540 332 530 C 402 521 470 502 518 470";
const TRACK_END = { x: 518, y: 470 };
const TICKET_POSITIONS = [
  [56, 152],
  [236, 152],
  [416, 152],
  [56, 326],
  [236, 326],
  [416, 326],
] as const;

/** A jagged receipt edge: 12 teeth of 22 units across a 264-unit-wide bill. */
const BILL_TEETH = Array.from({ length: 12 }, (_, i) => `L ${264 - (i + 1) * 22} ${(i + 1) % 2 === 0 ? 424 : 436}`).join(" ");
const BILL_PAPER = `M 20 0 H 244 Q 264 0 264 20 V 424 ${BILL_TEETH} V 20 Q 0 0 20 0 Z`;

const MARK_COLORS: Record<DishType, string> = { veg: "#1f8f4d", egg: "#a86e0c", nonveg: "#d62839" };

function Mark({ type, x, y, size = 16 }: { type: DishType; x: number; y: number; size?: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${size / 16})`} color={MARK_COLORS[type]} fill="none">
      <rect x="1.5" y="1.5" width="13" height="13" rx="1.8" stroke="currentColor" strokeWidth="1.7" />
      {type === "nonveg" ? (
        <path d="M 8 4.2 L 12 11.4 H 4 Z" fill="currentColor" />
      ) : (
        <circle cx="8" cy="8" r="3.3" fill="currentColor" />
      )}
    </g>
  );
}

/** Side-view delivery auto with a tiffin strapped on the roof. Local origin is the ground under the middle. */
function DeliveryAuto() {
  return (
    <g className="track-auto">
      <ellipse cx="0" cy="2" rx="68" ry="8" fill="#57101c" opacity=".16" />
      {/* body */}
      <path
        d="M -68 -13 C -72 -28 -66 -45 -46 -49 L 40 -49 C 57 -49 69 -38 75 -24 C 77 -17 74 -13 66 -13 Z"
        fill="#ffc247"
        stroke="#57101c"
        strokeWidth="3"
        strokeLinejoin="round"
      />
      {/* canopy & windows */}
      <path
        d="M -50 -50 C -45 -68 -34 -79 -18 -79 L 21 -79 C 33 -79 41 -73 47 -62 L 55 -49 Z"
        fill="#7b1421"
        stroke="#57101c"
        strokeWidth="3"
        strokeLinejoin="round"
      />
      <path d="M -35 -53 L -29 -70 L 7 -70 L 7 -53 Z" fill="#ffe4a8" stroke="#57101c" strokeWidth="2.4" strokeLinejoin="round" />
      <path d="M -24 -54 L -22 -64 L 2 -64 L 2 -54 Z" fill="#ffc247" opacity=".55" />
      <path d="M 23 -72 L 34 -66 L 45 -53 L 15 -53 L 15 -72 Z" fill="#fff0c9" stroke="#57101c" strokeWidth="2.4" strokeLinejoin="round" />
      <path d="M 22 -68 L 36 -56" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" opacity=".65" />
      <path d="M -46 -55 H 51" fill="none" stroke="#ffc247" strokeWidth="2.6" strokeLinecap="round" opacity=".9" />
      {/* roof tiffin */}
      <g className="auto-tiffin">
        <path d="M -9 -100 C -9 -110 9 -110 9 -100" fill="none" stroke="#57101c" strokeWidth="2.8" strokeLinecap="round" />
        <rect x="-20" y="-101" width="40" height="11" rx="4" fill="#fffaf0" stroke="#57101c" strokeWidth="2.6" />
        <rect x="-23" y="-91" width="46" height="13" rx="4.5" fill="#fffaf0" stroke="#57101c" strokeWidth="2.6" />
        <rect x="-4" y="-101" width="8" height="23" rx="2" fill="#e23744" opacity=".92" />
      </g>
      {/* trims & lights */}
      <rect x="-37" y="-39" width="74" height="15" rx="7.5" fill="#57101c" />
      <text x="0" y="-28.4" textAnchor="middle" fontSize="8.8" fontWeight="800" letterSpacing="1.5" fill="#ffe6ad">
        TWIGGY
      </text>
      <circle cx="61" cy="-27" r="6" fill="#fff7df" stroke="#57101c" strokeWidth="2.2" />
      <circle cx="-65" cy="-26" r="4.2" fill="#e23744" stroke="#57101c" strokeWidth="2" />
      <rect x="-74" y="-20" width="9" height="7" rx="3" fill="#57101c" />
      <rect x="68" y="-20" width="10" height="7" rx="3" fill="#57101c" />
      <path d="M -44 -19 C -42 -33 -28 -34 -26 -21" fill="none" stroke="#57101c" strokeWidth="2.8" strokeLinecap="round" />
      <path d="M 28 -21 C 29 -34 43 -33 46 -19" fill="none" stroke="#57101c" strokeWidth="2.8" strokeLinecap="round" />
      {/* wheels */}
      <g transform="translate(-42 -12)">
        <g className="auto-wheel">
          <circle r="14" fill="#57101c" stroke="#fff4df" strokeWidth="2.6" />
          <circle r="6.2" fill="#ffc247" />
          <circle r="2.4" fill="#57101c" />
          <path d="M 0 -6 V -9 M 6 0 H 9 M 0 6 V 9 M -6 0 H -9" stroke="#57101c" strokeWidth="1.5" strokeLinecap="round" />
        </g>
      </g>
      <g transform="translate(44 -12)">
        <g className="auto-wheel">
          <circle r="14" fill="#57101c" stroke="#fff4df" strokeWidth="2.6" />
          <circle r="6.2" fill="#ffc247" />
          <circle r="2.4" fill="#57101c" />
          <path d="M 0 -6 V -9 M 6 0 H 9 M 0 6 V 9 M -6 0 H -9" stroke="#57101c" strokeWidth="1.5" strokeLinecap="round" />
        </g>
      </g>
    </g>
  );
}

/**
 * The hero's live "order pass": an editorial pop-up kitchen diorama in which a
 * craving becomes a scanned menu reel, passes code safety checks, lands as a
 * thali, waits for a human YES on the full bill, and leaves on a delivery auto.
 * Decorative (aria-hidden) with a text equivalent and a final static frame for
 * prefers-reduced-motion.
 */
export function HeroDemo() {
  const [step, setStep] = useState(0);
  const [run, setRun] = useState(0);
  const [done, setDone] = useState(false);
  const [reduced, setReduced] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  const artRef = useRef<HTMLDivElement>(null);
  const autoMotionRef = useRef<SVGAnimateMotionElement>(null);

  const phaseIndex = Math.min(step, LAST_STEP);
  const phase = PHASES[phaseIndex] ?? PHASES[0]!;
  const tracking = phase.key === "track";
  const safeCount = DEMO_DISHES.filter((dish) => !dish.blocked).length;
  const keptOut = DEMO_DISHES.length - safeCount;
  const pad = (n: number) => String(n).padStart(2, "0");

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (event: MediaQueryListEvent) => setReduced(event.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  // Start the auto-rickshaw's SVG motion when the tracking act mounts. Waiting a
  // beat lets the CSS route draw begin first, so the auto chases the red line.
  useEffect(() => {
    if (!tracking || reduced) return;
    const timer = setTimeout(() => autoMotionRef.current?.beginElement(), 400);
    return () => clearTimeout(timer);
  }, [tracking, reduced]);

  useEffect(() => {
    if (reduced) {
      setStep(LAST_STEP);
      setDone(true);
      return;
    }
    setStep(0);
    setDone(false);
    let current = 0;
    let timer: ReturnType<typeof setTimeout>;
    const advance = () => {
      current += 1;
      if (current <= LAST_STEP) {
        setStep(current);
        timer = setTimeout(advance, HOLD[current] ?? 1500);
      } else {
        setDone(true);
      }
    };
    timer = setTimeout(advance, HOLD[0] ?? 900);
    return () => clearTimeout(timer);
  }, [run, reduced]);

  const replay = useCallback(() => {
    if (done && !reduced) setRun((n) => n + 1);
  }, [done, reduced]);

  const tilt = (event: PointerEvent<HTMLDivElement>) => {
    if (reduced || event.pointerType === "touch") return;
    const el = artRef.current;
    if (!el) return;
    const box = el.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width - 0.5;
    const y = (event.clientY - box.top) / box.height - 0.5;
    el.style.setProperty("--tilt-x", `${(-y * 3.2).toFixed(2)}deg`);
    el.style.setProperty("--tilt-y", `${(x * 4).toFixed(2)}deg`);
  };

  const resetTilt = () => {
    const el = artRef.current;
    if (!el) return;
    el.style.setProperty("--tilt-x", "0deg");
    el.style.setProperty("--tilt-y", "0deg");
  };

  return (
    <div className="genie-demo" role="group" aria-label="Animated demo of Genie filling a safe order">
      <p className="sr-only">{SCREEN_READER_SUMMARY}</p>

      <div
        ref={artRef}
        className="genie-stage"
        aria-hidden="true"
        data-phase={phase.key}
        data-plated={String(phase.key === "plate" || phase.key === "preview" || phase.key === "confirm")}
        data-billed={String(phase.key === "preview" || phase.key === "confirm")}
        data-confirmed={String(phase.key === "confirm")}
        data-tracking={String(tracking)}
        onPointerMove={tilt}
        onPointerLeave={resetTilt}
      >
        <div className="genie-art">
          <svg className="genie-svg" viewBox="0 0 640 640" focusable="false" role="presentation">
            <defs>
              <linearGradient id="passPaper" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="#fffdf8" />
                <stop offset="56%" stopColor="#fff8ea" />
                <stop offset="100%" stopColor="#fff1dc" />
              </linearGradient>
              <linearGradient id="passBubble" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="#f04a55" />
                <stop offset="55%" stopColor="#dd2f3d" />
                <stop offset="100%" stopColor="#bb1c2b" />
              </linearGradient>
              <linearGradient id="passDosa" x1="0" y1="0" x2="0.9" y2="1">
                <stop offset="0%" stopColor="#ffe29a" />
                <stop offset="38%" stopColor="#f8bb45" />
                <stop offset="78%" stopColor="#e19322" />
                <stop offset="100%" stopColor="#bd6d12" />
              </linearGradient>
              <radialGradient id="passSteel" cx="36%" cy="28%" r="82%">
                <stop offset="0%" stopColor="#ffffff" />
                <stop offset="56%" stopColor="#fbf5e9" />
                <stop offset="100%" stopColor="#e8d8bd" />
              </radialGradient>
              <linearGradient id="passRim" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stopColor="#ffe9ab" />
                <stop offset="48%" stopColor="#ecb247" />
                <stop offset="100%" stopColor="#c88720" />
              </linearGradient>
              <radialGradient id="passShadow" cx="50%" cy="50%" r="50%">
                <stop offset="0%" stopColor="#4a0812" stopOpacity=".5" />
                <stop offset="70%" stopColor="#4a0812" stopOpacity=".26" />
                <stop offset="100%" stopColor="#4a0812" stopOpacity="0" />
              </radialGradient>
              <radialGradient id="passSambar" cx="42%" cy="36%" r="70%">
                <stop offset="0%" stopColor="#ffc75e" />
                <stop offset="58%" stopColor="#e98a22" />
                <stop offset="100%" stopColor="#c25d10" />
              </radialGradient>
              <radialGradient id="passChutney" cx="40%" cy="34%" r="72%">
                <stop offset="0%" stopColor="#fffef9" />
                <stop offset="62%" stopColor="#f8f0da" />
                <stop offset="100%" stopColor="#e2cfa5" />
              </radialGradient>
              <radialGradient id="passSun" cx="50%" cy="45%" r="55%">
                <stop offset="0%" stopColor="#ffe1a0" stopOpacity=".9" />
                <stop offset="100%" stopColor="#ffd37a" stopOpacity=".34" />
              </radialGradient>
              <linearGradient id="passBeam" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="#ffd166" stopOpacity="0" />
                <stop offset="50%" stopColor="#ffe29a" stopOpacity=".9" />
                <stop offset="100%" stopColor="#ffd166" stopOpacity="0" />
              </linearGradient>
              <pattern id="passGrain" width="26" height="26" patternUnits="userSpaceOnUse">
                <circle cx="4" cy="5" r="0.75" fill="#7b1421" opacity=".075" />
                <circle cx="17" cy="14" r="0.6" fill="#7b1421" opacity=".055" />
                <circle cx="9" cy="22" r="0.5" fill="#7b1421" opacity=".05" />
                <circle cx="23" cy="4" r="0.45" fill="#7b1421" opacity=".05" />
              </pattern>
              <pattern id="passAwning" width="32" height="40" patternUnits="userSpaceOnUse">
                <rect width="16" height="40" fill="#e23744" />
                <rect x="16" width="16" height="40" fill="#ffc247" />
              </pattern>
              <clipPath id="reelClip">
                <rect x="192" y="202" width="256" height="334" rx="26" />
              </clipPath>
              <linearGradient id="passReelFadeTop" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#57101c" stopOpacity=".96" />
                <stop offset="100%" stopColor="#57101c" stopOpacity="0" />
              </linearGradient>
              <linearGradient id="passReelFadeBottom" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#57101c" stopOpacity="0" />
                <stop offset="100%" stopColor="#57101c" stopOpacity=".97" />
              </linearGradient>
              {/* One rolled masala dosa, drawn around its own centre. */}
              <g id="passDosaRoll">
                <ellipse cx="2" cy="22" rx="80" ry="14" fill="#7e4a10" opacity=".16" />
                <path
                  d="M -86 0 C -86 -17 -74 -25 -56 -26 L 60 -25 C 78 -25 90 -14 90 0 C 90 14 78 25 60 25 L -56 25 C -74 25 -86 16 -86 0 Z"
                  fill="url(#passDosa)"
                  stroke="#a35d0e"
                  strokeWidth="1.4"
                />
                <path d="M -68 -11 C -40 -20 28 -21 66 -12" fill="none" stroke="#ffefc0" strokeWidth="4.6" strokeLinecap="round" opacity=".6" />
                <path d="M -60 18 C -22 24 34 23 70 15" fill="none" stroke="#99540b" strokeWidth="3" strokeLinecap="round" opacity=".3" />
                <ellipse cx="77" cy="0" rx="15" ry="24" fill="#efaa39" stroke="#a35d0e" strokeWidth="1.4" />
                <path
                  d="M 75 8 C 70 1 78 -6 84 -1 C 89 5 82 14 75 10 C 67 6 70 -7 80 -8 C 90 -9 92 0 87 6"
                  fill="none"
                  stroke="#99540b"
                  strokeWidth="1.8"
                  strokeLinecap="round"
                  opacity=".75"
                />
                <ellipse cx="-52" cy="-7" rx="9" ry="4.4" fill="#a05a0e" opacity=".42" transform="rotate(-7 -52 -7)" />
                <ellipse cx="-20" cy="7" rx="10" ry="4.6" fill="#9c570c" opacity=".4" transform="rotate(5 -20 7)" />
                <ellipse cx="14" cy="-8" rx="7.5" ry="3.8" fill="#a35b0d" opacity=".42" transform="rotate(7 14 -8)" />
                <ellipse cx="42" cy="7" rx="7" ry="3.4" fill="#9c570c" opacity=".42" transform="rotate(6 42 7)" />
                <ellipse cx="-74" cy="1" rx="5.5" ry="16" fill="#ffd98c" opacity=".4" />
                <ellipse cx="-36" cy="-13" rx="3" ry="1.4" fill="#fff2c8" opacity=".75" transform="rotate(-14 -36 -13)" />
                <ellipse cx="26" cy="-12" rx="2.6" ry="1.2" fill="#fff2c8" opacity=".65" />
              </g>
            </defs>

            {/* The pass: a gold under-sheet and a warm paper card */}
            <rect className="pass-underlay" x="34" y="26" width="572" height="596" rx="38" fill="#ffcd6b" transform="rotate(-2.2 320 320)" />
            <rect className="pass-card" x="34" y="20" width="572" height="596" rx="38" fill="url(#passPaper)" stroke="#f2d5a5" strokeWidth="1.6" />
            <rect x="34" y="20" width="572" height="596" rx="38" fill="url(#passGrain)" pointerEvents="none" />

            {/* Header */}
            <g className="pass-header">
              <path d="M 65 46 C 66.8 54 69.8 57 78 58.5 C 69.8 60 66.8 63 65 71 C 63.2 63 60.2 60 52 58.5 C 60.2 57 63.2 54 65 46 Z" fill="#ffb52e" />
              <text className="pass-mono pass-brand" x="88" y="64">
                TWIGGYGENIE
              </text>
              <text className="pass-mono pass-brand-sub" x="252" y="64">
                KITCHEN PASS
              </text>
              {PHASES.map((p, i) => (
                <rect
                  key={p.key}
                  className="pass-tick"
                  x={446 + i * 20}
                  y="54"
                  width="15"
                  height="6"
                  rx="3"
                  data-on={i <= phaseIndex}
                  data-current={i === phaseIndex}
                />
              ))}
              <line x1="58" y1="94" x2="582" y2="94" stroke="#7b1421" strokeOpacity=".2" strokeWidth="2" strokeDasharray="2 6" strokeLinecap="round" />
            </g>

            <g className="pass-label" key={phase.key}>
              <circle cx="62" cy="126" r="4" fill="#e23744" />
              <text className="pass-mono" x="76" y="131">
                {phase.label}
              </text>
            </g>

            {/* 01 — Craving: a spoken, typed or Hinglish wish */}
            <g className="act act-craving">
              <g className="craving-bubble">
                <path d="M 138 424 L 126 486 Q 124 500 139 492 L 206 438 Z" fill="url(#passBubble)" />
                <rect x="58" y="170" width="524" height="268" rx="54" fill="url(#passBubble)" />
                <path d="M 100 195 C 134 186 188 184 236 187" fill="none" stroke="#fff" strokeOpacity=".2" strokeWidth="4" strokeLinecap="round" />
                <text className="pass-display bubble-line" x="320" y="242" textAnchor="middle">
                  Masala dosa for two,
                </text>
                <text className="pass-display bubble-line" x="320" y="298" textAnchor="middle">
                  veg, under ₹600.
                </text>
                <text className="pass-display bubble-line bubble-gold" x="320" y="354" textAnchor="middle">
                  No peanuts.
                </text>
                <circle cx="542" cy="194" r="5" fill="#ffd166" />
                <circle cx="552" cy="206" r="2.4" fill="#ffd166" opacity=".8" />
              </g>
              <g transform="translate(338 480)">
                <g className="craving-chip">
                  <rect x="-130" y="-19" width="260" height="38" rx="19" fill="#ffd166" stroke="#f0b22a" strokeWidth="1.5" />
                  <g className="voice-bars" transform="translate(-106 0)" fill="#7b1421">
                    <rect className="voice-bar" x="0" y="-8" width="4" height="16" rx="2" style={{ "--i": 0 } as CSSProperties} />
                    <rect className="voice-bar" x="8" y="-8" width="4" height="16" rx="2" style={{ "--i": 1 } as CSSProperties} />
                    <rect className="voice-bar" x="16" y="-8" width="4" height="16" rx="2" style={{ "--i": 2 } as CSSProperties} />
                    <rect className="voice-bar" x="24" y="-8" width="4" height="16" rx="2" style={{ "--i": 3 } as CSSProperties} />
                  </g>
                  <text className="pass-body" x="-64" y="5" fontSize="14.2" fontWeight="750" fill="#5a0f1b">
                    typed · spoken · Hinglish
                  </text>
                </g>
              </g>
              {/* a little dotted trail: the wish is on its way */}
              <path className="craving-trail trail-one" d="M 108 532 C 210 570 404 566 516 524" fill="none" stroke="#7b1421" strokeOpacity=".25" strokeWidth="2.4" strokeDasharray="1 9" strokeLinecap="round" />
              <path className="craving-trail trail-two" d="M 118 546 C 222 580 402 576 518 538" fill="none" stroke="#e23744" strokeOpacity=".22" strokeWidth="2.4" strokeDasharray="1 9" strokeLinecap="round" />
              <path className="craving-spark" d="M 530 512 C 531 518 532.6 519.6 538.5 521 C 532.6 522.4 531 524 530 530 C 529 524 527.4 522.4 521.5 521 C 527.4 519.6 529 518 530 512 Z" fill="#ffb52e" />
            </g>

            {/* 02 — Search: six city tags over a looping menu reel */}
            <g className="act act-search">
              {SEARCH_CITIES.map((city, i) => (
                <g key={city.name} className={`search-city${city.home ? " is-home" : ""}`} style={{ "--i": i } as CSSProperties}>
                  <g transform={`translate(${city.x} 0)`}>
                    <rect x="0" y="152" width={city.width} height="34" rx="17" className="city-pill" />
                    <circle cx="15" cy="169" r="3.4" className="city-dot" />
                    <text className="pass-body" x="25" y="174" fontSize="14" fontWeight="750">
                      {city.name}
                    </text>
                  </g>
                </g>
              ))}
              <g className="reel-window">
                <rect x="194" y="208" width="256" height="334" rx="26" fill="#3a0710" opacity=".18" />
                <rect x="192" y="202" width="256" height="334" rx="26" fill="#57101c" />
                <g clipPath="url(#reelClip)">
                  <g transform="translate(212 214)">
                    <g className="menu-reel">
                      {[0, 1].map((copy) =>
                        DEMO_DISHES.map((dish, i) => {
                          const index = copy * DEMO_DISHES.length + i;
                          return (
                            <g key={`${copy}-${dish.name}`} transform={`translate(0 ${index * 100})`}>
                              <rect x="0" y="0" width="216" height="88" rx="16" fill="#fffdf8" stroke="#57101c" strokeOpacity=".12" strokeWidth="1.4" />
                              <Mark type={dish.type} x={18} y={17} size={16} />
                              <text className="pass-body" x="44" y="32" fontSize="16" fontWeight="750" fill="#57101c">
                                {dish.name}
                              </text>
                              <text className="pass-mono" x="18" y="66" fontSize="13" fontWeight="700" fill="#c2202e">
                                ₹{dish.price}
                              </text>
                              <text className="pass-mono" x="198" y="66" textAnchor="end" fontSize="10.5" fill="#8e655e">
                                menu item
                              </text>
                            </g>
                          );
                        }),
                      )}
                    </g>
                  </g>
                  <rect x="192" y="202" width="256" height="30" fill="url(#passReelFadeTop)" />
                  <rect x="192" y="506" width="256" height="30" fill="url(#passReelFadeBottom)" />
                  <rect className="scan-beam" x="204" y="208" width="232" height="5" rx="2.5" fill="url(#passBeam)" />
                </g>
                <rect x="196.5" y="206.5" width="247" height="325" rx="22.5" fill="none" stroke="#ffd77a" strokeOpacity=".22" strokeWidth="1.5" />
              </g>
              <g transform="translate(320 566)">
                <g className="search-count">
                  <rect x="-138" y="-17" width="276" height="34" rx="17" fill="#ffd77a" stroke="#f0b12b" strokeWidth="1.5" />
                  <text className="pass-mono" x="0" y="5" textAnchor="middle" fontSize="13.5" fontWeight="800" fill="#57101c">
                    120 kitchens · 3,000 dishes
                  </text>
                </g>
              </g>
            </g>

            {/* 03 — Filter: code checks each dish and keeps unsafe ones out */}
            <g className="act act-filter">
              {DEMO_DISHES.map((dish, i) => {
                const bad = Boolean(dish.blocked);
                const pos = TICKET_POSITIONS[i]!;
                return (
                  <g key={dish.name} transform={`translate(${pos[0]} ${pos[1]})`}>
                    <g className={`ticket${bad ? " is-bad" : " is-good"}`} style={{ "--i": i, "--tilt": `${i % 2 ? 3 : -3}deg` } as CSSProperties}>
                      <g className="ticket-skin">
                        <rect className="ticket-card" x="0" y="0" width="168" height="158" rx="18" fill="#fffdf8" stroke="#7b1421" strokeOpacity=".14" strokeWidth="1.6" />
                        {!bad && <rect className="ticket-good-rim" x="0" y="0" width="168" height="158" rx="18" fill="none" stroke="#1f8f4d" strokeWidth="2.6" />}
                        <Mark type={dish.type} x={16} y={15} size={16} />
                        <text className="pass-body" x="15" y="58" fontSize="15" fontWeight="750" fill="#57101c">
                          {dish.name}
                        </text>
                        <text className="pass-mono" x="15" y="80" fontSize="12.5" fontWeight="700" fill="#c2202e">
                          ₹{dish.price}
                        </text>
                        <g transform="translate(14 103)">
                          <g className={`ticket-verdict ${bad ? "verdict-bad" : "verdict-good"}`}>
                            <rect width="140" height="32" rx="16" />
                            {bad ? (
                              <path d="M 19 11 L 27 19 M 27 11 L 19 19" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" />
                            ) : (
                              <path d="M 18 16.5 L 22.5 21 L 31 11.5" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
                            )}
                            <text className="pass-body" x="80" y="21" textAnchor="middle" fontSize="12.8" fontWeight="750">
                              {bad ? dish.blocked : "safe for you"}
                            </text>
                          </g>
                        </g>
                        <g transform={`translate(147 25) rotate(${bad ? 8 : 0})`}>
                          <g className={`ticket-badge ${bad ? "badge-bad" : "badge-good"}`}>
                            <circle r="11.5" />
                            {bad ? (
                              <path d="M -3.8 -3.8 L 3.8 3.8 M 3.8 -3.8 L -3.8 3.8" fill="none" stroke="#fff9ed" strokeWidth="2.4" strokeLinecap="round" />
                            ) : (
                              <path d="M -4.6 0.4 L -1.4 3.6 L 4.8 -3.4" fill="none" stroke="#fff9ed" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
                            )}
                          </g>
                        </g>
                      </g>
                    </g>
                  </g>
                );
              })}
              <g transform="translate(152 514)">
                <g className="filter-chip chip-kept">
                  <rect width="174" height="34" rx="17" />
                  <path d="M 22 17 L 27 22 L 37 11" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
                  <text className="pass-body" x="47" y="22" fontSize="14" fontWeight="750">
                    {safeCount} matches kept
                  </text>
                </g>
              </g>
              <g transform="translate(342 514)">
                <g className="filter-chip chip-out">
                  <rect width="148" height="34" rx="17" />
                  <path d="M 17 12 L 25 20 M 25 12 L 17 20" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" />
                  <text className="pass-body" x="34" y="22" fontSize="14" fontWeight="750">
                    {keptOut} kept out
                  </text>
                </g>
              </g>
            </g>

            {/* 04–06 — Thali and the full-bill confirmation */}
            <g className="act act-plate">
              <g className="plate-scene">
                <rect x="88" y="170" width="464" height="382" rx="46" fill="#ffe2a1" stroke="#f0bd55" strokeWidth="2" transform="rotate(-4 320 360)" />
                <rect x="102" y="184" width="436" height="354" rx="36" fill="none" stroke="#e23744" strokeOpacity=".32" strokeWidth="2.2" strokeDasharray="3 8" strokeLinecap="round" transform="rotate(-4 320 360)" />

                <ellipse cx="320" cy="380" rx="238" ry="176" fill="url(#passShadow)" />
                <ellipse className="thali-rim" cx="320" cy="354" rx="226" ry="168" fill="url(#passSteel)" stroke="url(#passRim)" strokeWidth="8" />
                <ellipse cx="320" cy="352" rx="196" ry="142" fill="none" stroke="#d7bd8f" strokeOpacity=".55" strokeWidth="2" />
                <ellipse cx="320" cy="352" rx="184" ry="132" fill="none" stroke="#e23744" strokeOpacity=".18" strokeWidth="2" strokeDasharray="1.5 9" strokeLinecap="round" />

                {/* steam */}
                <g className="pass-steam" fill="none" stroke="#fffdf6" strokeWidth="4.4" strokeLinecap="round">
                  <path d="M 198 276 C 180 254 212 240 194 212" />
                  <path d="M 242 262 C 228 242 254 228 240 202" />
                  <path d="M 286 254 C 278 236 298 230 292 212" />
                </g>

                {/* thali: two rolled masala dosas, sambar and coconut chutney */}
                <g className="food-piece dosa-roll r1">
                  <use href="#passDosaRoll" transform="translate(234 308) rotate(-24)" />
                </g>
                <g className="food-piece dosa-roll r2">
                  <use href="#passDosaRoll" transform="translate(272 374) rotate(-24)" />
                </g>
                <g className="food-piece bowl-piece b1">
                  <g transform="translate(450 302)">
                    <circle cy="5" r="47" fill="#7e4a10" opacity=".16" />
                    <circle r="47" fill="#fffdf8" stroke="#dcc49c" strokeWidth="2.6" />
                    <circle r="38" fill="url(#passSambar)" stroke="#b35d10" strokeWidth="1.6" />
                    <path d="M -23 -17 C -10 -28 12 -29 27 -17" fill="none" stroke="#ffdf94" strokeWidth="3.4" strokeLinecap="round" opacity=".55" />
                    <ellipse cx="-12" cy="-9" rx="3.4" ry="2" fill="#6f390a" transform="rotate(22 -12 -9)" />
                    <ellipse cx="10" cy="-14" rx="3" ry="1.8" fill="#6f390a" transform="rotate(-18 10 -14)" />
                    <ellipse cx="16" cy="9" rx="3.4" ry="1.9" fill="#6f390a" transform="rotate(34 16 9)" />
                    <ellipse cx="-17" cy="12" rx="3.1" ry="1.8" fill="#6f390a" transform="rotate(-28 -17 12)" />
                    <circle cx="1" cy="2" r="2.2" fill="#6f390a" />
                    <path d="M -2 12 C 5 3 15 5 18 12 C 10 17 4 16 -2 12 Z" fill="#2f8a44" />
                    <path d="M -11 3 C -18 -1 -18 -10 -10 -13 C -5 -8 -5 -2 -11 3 Z" fill="#3b9d52" />
                    <path d="M 5 -7 C 9 -13 17 -13 20 -7 C 15 -3 9 -3 5 -7 Z" fill="#2f8a44" />
                  </g>
                </g>
                <g className="food-piece bowl-piece b2">
                  <g transform="translate(458 398)">
                    <circle cy="5" r="38" fill="#7e4a10" opacity=".16" />
                    <circle r="38" fill="#fffdf8" stroke="#dcc49c" strokeWidth="2.6" />
                    <circle r="30" fill="url(#passChutney)" stroke="#cdb98f" strokeWidth="1.4" />
                    <path d="M -17 2 C -11 -10 6 -14 17 -4 C 23 3 18 13 8 15 C -3 18 -17 13 -17 2 Z" fill="none" stroke="#b3bf90" strokeWidth="2.6" strokeLinecap="round" opacity=".55" />
                    <path d="M -5 -4 C 0 -10 9 -9 11 -3 C 6 1 0 1 -5 -4 Z" fill="#2f8a44" />
                    <ellipse cx="8" cy="6" rx="2.8" ry="1.6" fill="#8d7525" transform="rotate(25 8 6)" />
                    <ellipse cx="-9" cy="8" rx="2.6" ry="1.5" fill="#8d7525" transform="rotate(-20 -9 8)" />
                    <circle cx="1" cy="13" r="1.8" fill="#8d7525" />
                  </g>
                </g>

                {/* restaurant pick flag */}
                <g className="plate-flag">
                  <path d="M 322 278 L 340 170" fill="none" stroke="#57101c" strokeWidth="3.8" strokeLinecap="round" />
                  <circle cx="340" cy="168" r="5" fill="#ffc247" stroke="#57101c" strokeWidth="2" />
                  <g className="plate-flag-cloth">
                    <path d="M 340 164 L 516 164 L 497 186 L 516 208 L 340 208 Z" fill="#7b1421" />
                    <circle cx="354" cy="186" r="4" fill="#ffc247" />
                    <text className="pass-body" x="368" y="191.5" fontSize="16.5" fontWeight="800" fill="#fff8ea">
                      Sweet Corner 85
                    </text>
                  </g>
                </g>
              </g>

              <g transform="translate(320 554)">
                <g className="plate-tag">
                  <rect x="-152" y="-19" width="304" height="38" rx="19" fill="#57101c" />
                  <circle cx="-126" cy="0" r="6" fill="#ffc247" />
                  <text className="pass-body" x="10" y="5.5" textAnchor="middle" fontSize="14.5" fontWeight="750" fill="#fff8eb">
                    2 × Masala Dosa · ₹544
                  </text>
                </g>
              </g>
            </g>

            {/* Full bill, YES tap, confirmation seal */}
            <g className="act act-billing">
              <g transform="translate(300 144)">
                <g className="bill-paper">
                  <rect x="5" y="12" width="264" height="430" rx="20" fill="#4a0712" opacity=".16" />
                  <g transform="rotate(1.3 132 218)">
                    <path d={BILL_PAPER} fill="#fffefb" stroke="#ecd8b8" strokeWidth="1.5" strokeLinejoin="round" />
                    <rect x="0" y="0" width="264" height="80" rx="20" fill="#ffd77a" opacity=".33" />
                    <text className="pass-mono bill-kicker bill-kicker-preview" x="24" y="34">
                      BILL PREVIEW
                    </text>
                    <text className="pass-mono bill-kicker bill-kicker-done" x="24" y="34">
                      ORDER PLACED
                    </text>
                    <text className="pass-display bill-store" x="24" y="76" fontSize="18.5" fontWeight="800" fill="#57101c">
                      Sweet Corner 85
                    </text>
                    <text className="pass-body" x="24" y="98" fontSize="13.2" fill="#8a6159">
                      Bengaluru · about 23 min
                    </text>
                    <line x1="24" y1="116" x2="240" y2="116" stroke="#7b1421" strokeOpacity=".22" strokeWidth="1.8" strokeDasharray="2 5" strokeLinecap="round" />

                    <Mark type="veg" x={24} y={134} size={16} />
                    <text className="pass-body" x="48" y="152" fontSize="16.5" fontWeight="750" fill="#57101c">
                      2 × Masala Dosa
                    </text>
                    <text className="pass-mono" x="240" y="152" textAnchor="end" fontSize="15.5" fontWeight="700" fill="#57101c">
                      ₹544
                    </text>
                    <text className="pass-body" x="48" y="172" fontSize="12.2" fill="#8a6159">
                      ₹272 each
                    </text>
                    <line x1="24" y1="190" x2="240" y2="190" stroke="#7b1421" strokeOpacity=".22" strokeWidth="1.8" strokeDasharray="2 5" strokeLinecap="round" />

                    <text className="pass-body" x="24" y="224" fontSize="18" fontWeight="750" fill="#57101c">
                      Total
                    </text>
                    <text className="pass-display" x="240" y="227" textAnchor="end" fontSize="27" fontWeight="850" fill="#c2202e">
                      ₹544
                    </text>
                    <rect x="24" y="242" width="218" height="30" rx="15" fill="#e6f4ea" />
                    <path d="M 37 257.5 L 41 261.5 L 48 254" fill="none" stroke="#1f8f4d" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                    <text className="pass-body" x="55" y="261.5" fontSize="12.4" fontWeight="750" fill="#176f3d">
                      ₹56 under your ₹600 budget
                    </text>
                    <line x1="24" y1="288" x2="240" y2="288" stroke="#7b1421" strokeOpacity=".22" strokeWidth="1.8" strokeDasharray="2 5" strokeLinecap="round" />

                    <text className="pass-body" x="132" y="314" textAnchor="middle" fontSize="15.5" fontWeight="750" fill="#57101c">
                      Shall I place it?
                    </text>

                    <g transform="translate(34 328)">
                      <g className="yes-idle">
                        <rect x="0" y="4" width="196" height="52" rx="26" fill="#a91625" opacity=".3" />
                        <rect x="0" y="0" width="196" height="52" rx="26" fill="#e23744" />
                        <rect className="yes-sheen" x="8" y="4" width="180" height="20" rx="10" fill="#fff" opacity=".12" />
                        <text className="pass-display" x="98" y="32" textAnchor="middle" fontSize="15.5" fontWeight="800" letterSpacing=".3" fill="#fff">
                          YES, PLACE ORDER
                        </text>
                      </g>
                      <g className="yes-done">
                        <rect x="0" y="4" width="196" height="52" rx="26" fill="#145f35" opacity=".28" />
                        <rect x="0" y="0" width="196" height="52" rx="26" fill="#1f8f4d" />
                        <path d="M 32 27 L 40 35 L 55 18" fill="none" stroke="#fff" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" />
                        <text className="pass-display" x="122" y="32" textAnchor="middle" fontSize="14" fontWeight="800" letterSpacing=".3" fill="#fff">
                          ORDER PLACED
                        </text>
                      </g>
                    </g>

                    <text className="pass-body" x="132" y="412" textAnchor="middle" fontSize="11.2" fill="#8a6159">
                      Nothing is ordered until you say yes.
                    </text>

                    {/* the tap */}
                    <g transform="translate(208 354)">
                      <circle className="tap-ripple" r="9" fill="none" stroke="#e23744" strokeWidth="2.5" />
                      <g className="tap-cursor">
                        <path d="M 0 0 L 0 28.8 L 7.2 22.2 L 13.2 34.8 L 18.2 32.6 L 12.4 20.4 L 21.6 19.9 Z" fill="#fffaf0" stroke="#57101c" strokeWidth="2.2" strokeLinejoin="round" />
                      </g>
                    </g>

                    {/* the confirmation seal, stamped over the top-right corner */}
                    <g transform="translate(236 47)">
                      <g className="confirm-stamp">
                        <g transform="rotate(-9)">
                          <circle r="44" fill="#fff8ea" fillOpacity=".95" stroke="#d62839" strokeWidth="3.8" />
                          <circle r="36.5" fill="none" stroke="#d62839" strokeWidth="1.5" strokeDasharray="2 4.2" />
                          <text className="pass-display" x="0" y="-2" textAnchor="middle" fontSize="10.4" fontWeight="850" letterSpacing=".22" fill="#c2202e">
                            CONFIRMED
                          </text>
                          <text className="pass-display" x="0" y="11.5" textAnchor="middle" fontSize="9.8" fontWeight="800" letterSpacing=".25" fill="#c2202e">
                            BY YOU
                          </text>
                          <path d="M -9.5 -25 L -6 -21 L 1.5 -27" fill="none" stroke="#d62839" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
                          <circle cx="0" cy="-31" r="1.7" fill="#d62839" />
                          <circle cx="-20" cy="14" r="1.4" fill="#d62839" />
                          <circle cx="20" cy="14" r="1.4" fill="#d62839" />
                        </g>
                      </g>
                      <g className="confirm-sparks">
                        <circle cx="0" cy="0" r="3.6" style={{ "--sx": "64px", "--sy": "-38px", "--d": "0ms" } as CSSProperties} />
                        <circle cx="0" cy="0" r="3" style={{ "--sx": "72px", "--sy": "24px", "--d": "60ms" } as CSSProperties} />
                        <rect x="-3" y="-3" width="7" height="7" rx="1.5" style={{ "--sx": "16px", "--sy": "-68px", "--d": "30ms" } as CSSProperties} />
                        <rect x="-3" y="-3" width="6.5" height="6.5" rx="1.5" style={{ "--sx": "-54px", "--sy": "-52px", "--d": "0ms" } as CSSProperties} />
                        <circle cx="0" cy="0" r="2.8" style={{ "--sx": "-66px", "--sy": "36px", "--d": "80ms" } as CSSProperties} />
                        <circle cx="0" cy="0" r="3.2" style={{ "--sx": "38px", "--sy": "62px", "--d": "90ms" } as CSSProperties} />
                      </g>
                    </g>
                  </g>
                </g>
              </g>
            </g>

            {/* 07 — Tracking: from Sweet Corner 85 to a doorstep in 23 minutes */}
            <g className="act act-track">
              <circle className="track-sun" cx="500" cy="276" r="94" fill="url(#passSun)" />
              <circle className="track-orbit" cx="500" cy="276" r="104" fill="none" stroke="#e7b75e" strokeOpacity=".7" strokeWidth="1.8" strokeDasharray="2 8" strokeLinecap="round" />
              <path className="track-star" d="M 402 172 C 404 182 406.5 184.5 416 186.5 C 406.5 188.5 404 191 402 201 C 400 191 397.5 188.5 388 186.5 C 397.5 184.5 400 182 402 172 Z" fill="#ffc247" opacity=".85" />
              <circle cx="586" cy="318" r="4" fill="#e23744" opacity=".5" />
              <circle cx="428" cy="228" r="3" fill="#ffb52e" opacity=".7" />

              {/* the route */}
              <path d={TRACK_PATH} fill="none" stroke="#edcf96" strokeWidth="28" strokeLinecap="round" />
              <path d={TRACK_PATH} fill="none" stroke="#fbe9c5" strokeWidth="23" strokeLinecap="round" />
              <path className="track-route" d={TRACK_PATH} pathLength={100} fill="none" stroke="#e23744" strokeWidth="4.4" strokeLinecap="round" />

              {/* roadside: a tree by the kitchen, a bush by home, a few tufts */}
              <g className="track-land">
                <g transform="translate(104 534)">
                  <ellipse cx="0" cy="28" rx="26" ry="6" fill="#57101c" opacity=".1" />
                  <rect x="-4" y="2" width="8" height="27" rx="3.5" fill="#9a6634" />
                  <circle cx="-13" cy="0" r="13" fill="#86b06a" />
                  <circle cx="12" cy="-2" r="14" fill="#759e5c" />
                  <circle cx="0" cy="-15" r="15" fill="#9ac47e" />
                  <circle cx="-5" cy="-13" r="2.8" fill="#ffd166" />
                  <circle cx="11" cy="-7" r="2.2" fill="#ffd166" opacity=".9" />
                  <circle cx="2" cy="-24" r="1.8" fill="#fff3cf" opacity=".9" />
                </g>
                <g transform="translate(552 546)">
                  <ellipse cx="0" cy="15" rx="30" ry="6" fill="#57101c" opacity=".09" />
                  <circle cx="-16" cy="2" r="14" fill="#86b06a" />
                  <circle cx="14" cy="3" r="13" fill="#759e5c" />
                  <circle cx="0" cy="-7" r="17" fill="#9ac47e" />
                  <circle cx="-7" cy="-10" r="2.6" fill="#ffd166" />
                  <circle cx="10" cy="-3" r="2" fill="#ffd166" opacity=".9" />
                </g>
                <g fill="none" stroke="#9ac47e" strokeWidth="2.4" strokeLinecap="round">
                  <path d="M 280 574 L 283 566 M 286 574 L 288 562 M 292 574 L 297 567" />
                  <path d="M 392 568 L 394 561 M 398 568 L 402 558" />
                </g>
                <circle cx="262" cy="566" r="2.2" fill="#ffb52e" />
                <circle cx="374" cy="570" r="2" fill="#e23744" opacity=".65" />
                <circle cx="418" cy="562" r="2.2" fill="#ffb52e" />
              </g>

              {/* the delivery auto */}
              {tracking &&
                (reduced ? (
                  <g transform={`translate(${TRACK_END.x} ${TRACK_END.y})`}>
                    <DeliveryAuto />
                  </g>
                ) : (
                  <g className="track-auto-move">
                    <animateMotion ref={autoMotionRef} dur="2.3s" begin="indefinite" fill="freeze" path={TRACK_PATH} rotate="0" />
                    <DeliveryAuto />
                  </g>
                ))}

              {/* Sweet Corner 85 */}
              <g className="track-store">
                <ellipse cx="163" cy="354" rx="98" ry="10" fill="#57101c" opacity=".12" />
                <rect x="90" y="260" width="148" height="94" rx="13" fill="#fffdf8" stroke="#ecd3ab" strokeWidth="1.6" />
                <rect x="104" y="278" width="76" height="50" rx="8" fill="#ffe4a8" stroke="#e9c78f" strokeWidth="1.5" />
                <g transform="translate(142 308)">
                  <ellipse cx="-16" cy="4" rx="19" ry="7" fill="#e5a12c" />
                  <path d="M -34 3 C -25 -6 -8 -5 -1 3 C -10 8 -25 8 -34 3 Z" fill="#ffcb62" stroke="#bd7717" strokeWidth="1.3" />
                  <ellipse cx="16" cy="4" rx="19" ry="7" fill="#e5a12c" />
                  <path d="M -2 3 C 7 -6 24 -5 31 3 C 22 8 7 8 -2 3 Z" fill="#ffcb62" stroke="#bd7717" strokeWidth="1.3" />
                  <path d="M -15 -11 C -20 -17 -11 -19 -15 -26 M 2 -11 C -3 -17 6 -19 2 -26" fill="none" stroke="#fffaf0" strokeWidth="2.5" strokeLinecap="round" opacity=".85" />
                </g>
                <rect x="192" y="270" width="34" height="84" rx="7" fill="#7b1421" />
                <circle cx="200" cy="314" r="3.1" fill="#ffc247" />
                <circle cx="209" cy="289" r="8" fill="#ffe4a8" stroke="#5a0f1b" strokeWidth="1.5" />
                {[0, 1, 2, 3, 4].map((i) => (
                  <circle key={i} cx={98.2 + i * 32.4} cy="257" r="16.2" fill={i % 2 ? "#ffc247" : "#e23744"} />
                ))}
                <rect x="82" y="221" width="162" height="36" rx="8" fill="url(#passAwning)" />
                <rect x="88" y="266" width="150" height="5" rx="2.5" fill="#57101c" opacity=".1" />
                <g className="store-sign">
                  <rect x="82" y="178" width="162" height="34" rx="11" fill="#7b1421" />
                  <circle cx="96" cy="195" r="3" fill="#ffc247" />
                  <circle cx="230" cy="195" r="3" fill="#ffc247" />
                  <text className="pass-body" x="163" y="200" textAnchor="middle" fontSize="14.8" fontWeight="800" fill="#fff8ea">
                    Sweet Corner 85
                  </text>
                </g>
              </g>

              {/* home */}
              <g className="track-home">
                <ellipse cx="514" cy="355" rx="64" ry="8" fill="#57101c" opacity=".12" />
                <rect x="554" y="252" width="13" height="28" rx="3" fill="#7b1421" />
                <rect x="551" y="249" width="19" height="6" rx="2.5" fill="#57101c" />
                <rect x="478" y="290" width="72" height="64" rx="8" fill="#fffdf8" stroke="#ecd3ab" strokeWidth="1.6" />
                <path d="M 444 298 L 506 238 Q 514 230 522 238 L 584 298 Z" fill="#7b1421" stroke="#57101c" strokeWidth="3" strokeLinejoin="round" />
                <path d="M 452 298 H 576" fill="none" stroke="#ffc247" strokeWidth="4" strokeLinecap="round" />
                <circle cx="491" cy="313" r="9.5" fill="#ffd166" stroke="#d99b2a" strokeWidth="1.8" />
                <path d="M 491 310.5 V 315.5 M 488.5 313 H 493.5" stroke="#7b1421" strokeWidth="1.6" strokeLinecap="round" />
                <rect x="507" y="312" width="22" height="42" rx="5" fill="#e23744" />
                <circle cx="512" cy="334" r="2.4" fill="#ffd166" />
                <g transform="translate(561 335)">
                  <circle className="arrive-ping" r="17" fill="none" stroke="#1f8f4d" strokeWidth="2.2" />
                  <g className="arrive-check">
                    <circle r="17" fill="#1f8f4d" stroke="#fffaf0" strokeWidth="3" />
                    <path d="M -7 0.5 L -2.2 5.2 L 7.2 -4.5" fill="none" stroke="#fff" strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
                  </g>
                </g>
              </g>

              {/* 23 minute flag */}
              <g className="track-eta">
                <path d="M 498 202 L 518 202 L 508 218 Z" fill="#ffc247" />
                <rect x="446" y="162" width="128" height="42" rx="21" fill="#ffc247" stroke="#f0ad26" strokeWidth="2" />
                <circle cx="470" cy="183" r="8" fill="none" stroke="#57101c" strokeWidth="2.2" />
                <path d="M 470 178 V 183 L 473.4 185.4" fill="none" stroke="#57101c" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round" />
                <text className="pass-mono" x="486" y="189" fontSize="16.5" fontWeight="800" fill="#57101c">
                  23 min
                </text>
              </g>
            </g>
          </svg>
        </div>
      </div>

      <div className="genie-dock">
        <span className="dock-count" aria-hidden="true">
          <b>{pad(phaseIndex + 1)}</b>/{pad(PHASES.length)}
        </span>
        <p className="dock-status" key={phase.key} aria-hidden="true">
          <strong>{phase.title}</strong>
          <span>{phase.detail}</span>
        </p>
        <button type="button" className="demo-replay" onClick={replay} disabled={!done || reduced} aria-label="Replay the demo">
          <Icon name="replay" />
          <span>Replay</span>
        </button>
      </div>
    </div>
  );
}
