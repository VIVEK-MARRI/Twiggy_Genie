/** Voice in and out with the browser's own speech engines. Nothing is recorded by Twiggy. */
import { useCallback, useEffect, useRef, useState } from "react";

const Recognition: any =
  typeof window === "undefined" ? null : ((window as any).SpeechRecognition ?? (window as any).webkitSpeechRecognition);

export function useDictation(onText: (text: string, final: boolean) => void) {
  const [listening, setListening] = useState(false);
  const [problem, setProblem] = useState("");
  const active = useRef<any>(null);
  const handler = useRef(onText);
  handler.current = onText;

  const toggle = useCallback(() => {
    if (active.current) {
      active.current.stop();
      return;
    }
    if (!Recognition) return;
    const engine = new Recognition();
    engine.lang = "en-IN"; // understands Indian English and most Hinglish
    engine.interimResults = true;
    engine.onresult = (event: any) => {
      const text = Array.from(event.results as ArrayLike<any>, (r) => r[0].transcript).join("");
      handler.current(text, event.results[event.results.length - 1].isFinal);
    };
    engine.onerror = (event: any) => {
      if (event.error === "not-allowed") setProblem("Allow the microphone in your browser to speak to Genie.");
      else if (event.error !== "aborted") setProblem("I could not hear that. Try again or type it.");
    };
    engine.onend = () => {
      active.current = null;
      setListening(false);
    };
    setProblem("");
    active.current = engine;
    setListening(true);
    try {
      engine.start();
    } catch {
      active.current = null;
      setListening(false);
      setProblem("Voice input could not start. Try again or type your message.");
    }
  }, []);

  useEffect(() => () => active.current?.abort(), []);
  return { supported: Boolean(Recognition), listening, problem, toggle };
}

export const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

export function speak(text: string) {
  if (!canSpeak) return;
  speechSynthesis.cancel();
  const words = new SpeechSynthesisUtterance(text.replaceAll("**", "").replaceAll("₹", "rupees "));
  words.lang = /[\u0900-\u097f]/.test(text) ? "hi-IN" : "en-IN";
  speechSynthesis.speak(words);
}
