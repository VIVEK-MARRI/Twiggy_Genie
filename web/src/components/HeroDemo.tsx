import { useCallback, useEffect, useState } from "react";
import { Icon } from "./Icon";
import {
  CHAT,
  DOCKET,
  LAST_STEP,
  SCREEN_READER_SUMMARY,
  STEP_DELAYS,
} from "./demo-data";

/**
 * The hero's one authored moment: a chat with an assistant that calls MCP
 * tools while a kitchen docket prints the order. The whole thing is decorative
 * (aria-hidden) with a text equivalent, and shows fully rendered under
 * prefers-reduced-motion or without JavaScript.
 */
export function HeroDemo() {
  const [step, setStep] = useState(0);
  const [run, setRun] = useState(0);
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(mq.matches);
    const onChange = (e: MediaQueryListEvent) => setReduced(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    if (reduced) {
      setStep(LAST_STEP);
      return;
    }
    setStep(0);
    let i = 0;
    let timer: ReturnType<typeof setTimeout>;
    const advance = () => {
      setStep(i);
      i += 1;
      if (i <= LAST_STEP) timer = setTimeout(advance, STEP_DELAYS[i] ?? 1200);
    };
    timer = setTimeout(advance, STEP_DELAYS[0] ?? 700);
    return () => clearTimeout(timer);
  }, [run, reduced]);

  const replay = useCallback(() => setRun((n) => n + 1), []);
  const finished = step >= LAST_STEP;

  return (
    <div className="demo" role="group" aria-label="Product demo with example data">
      <p className="sr-only">{SCREEN_READER_SUMMARY}</p>

      <div className="demo-stage" aria-hidden="true">
        <div className="demo-chat">
          <div className="chat-head">
            <span className="chat-live" />
            <span>Your AI assistant</span>
            <span className="chat-conn">
              <span className="mono">twiggy-genie</span> connected
            </span>
          </div>

          <div className="chat-body">
            {CHAT.map((item) => {
              const shown = step >= item.at;
              if (item.kind === "tool") {
                const running = step === item.at;
                return (
                  <div
                    key={item.id}
                    className="demo-item tool"
                    data-shown={shown}
                    data-running={running}
                  >
                    <span className="tool-state">
                      {running ? <span className="spinner" /> : <Icon name="check" />}
                    </span>
                    <span className="mono tool-name">{item.tool}</span>
                    <span className="mono tool-args">{item.args}</span>
                    <span className="tool-result">{running ? "…" : item.result}</span>
                  </div>
                );
              }
              return (
                <div
                  key={item.id}
                  className={`demo-item bubble bubble-${item.kind}`}
                  data-shown={shown}
                >
                  {item.text}
                </div>
              );
            })}
          </div>
        </div>

        <div className="docket-wrap">
          <div className="docket">
            <div className="docket-body mono">
              {DOCKET.map((line) => (
                <div
                  key={line.id}
                  className={`dk-line dk-${line.tone ?? "item"}`}
                  data-shown={step >= line.at}
                >
                  {line.tone === "rule" ? (
                    <span className="dk-rule" />
                  ) : (
                    <>
                      <span>{line.left}</span>
                      {line.right ? <span>{line.right}</span> : null}
                    </>
                  )}
                </div>
              ))}
              <div className="dk-foot" data-shown={step >= 3}>
                Demo data. Nothing was ordered.
              </div>
            </div>
            <div className="stamp" data-shown={step >= 6}>
              <span>Confirmed</span>
              <span>by you</span>
            </div>
          </div>
        </div>
      </div>

      <button
        type="button"
        className="demo-replay"
        onClick={replay}
        disabled={!finished}
        aria-label="Replay the demo"
      >
        <Icon name="replay" />
        Replay
      </button>
    </div>
  );
}
