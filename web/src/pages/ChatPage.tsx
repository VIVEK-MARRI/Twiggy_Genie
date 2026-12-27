import { type FormEvent, Fragment, useCallback, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { ApiError, call, type Profile, rupees, sendChat, type Suggestions } from "../api";
import { applyEvent, type Message, newMessage, statusUpdate } from "../chat";
import { Icon } from "../components/Icon";
import { Slip } from "../components/Slip";
import { ToolTrace } from "../components/ToolTrace";
import { VegMark } from "../components/VegMark";
import { CHAT_KEY } from "../App";
import { useLive } from "../live";
import { Bonus } from "../components/Bonus";
import { ChatHistory } from "../components/ChatHistory";
import { canSpeak, speak, useDictation } from "../voice";

const NARROW = "(max-width: 58rem)"; // the same breakpoint as styles.css
const SIDEBAR_KEY = "twiggy-sidebar";

function sidebarStartsOpen(): boolean {
  return !window.matchMedia(NARROW).matches && localStorage.getItem(SIDEBAR_KEY) !== "closed";
}

export function ChatPage({ profile }: { profile: Profile }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [readAloud, setReadAloud] = useState(false);
  const [slipOpen, setSlipOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(sidebarStartsOpen);
  const historyMoved = useRef(false); // the person opened or closed it, so focus follows
  const [listVersion, setListVersion] = useState(0);
  const [activeId, setActiveId] = useState<string | null>(sessionStorage.getItem(CHAT_KEY));
  const chatId = useRef(sessionStorage.getItem(CHAT_KEY));
  const end = useRef<HTMLDivElement>(null);
  const sending = useRef(false);
  const location = useLocation();
  const navigate = useNavigate();

  const add = useCallback((message: Message) => setMessages((all) => [...all, message]), []);
  const live = useLive((order) => add(newMessage("update", statusUpdate(order))));

  const last = messages.findLast((m) => m.from !== "update");
  // The preview is only good for the cart it was made from.
  const awaitingYes =
    !busy &&
    last?.from === "genie" &&
    ((last.preview !== undefined && last.preview.total === live.cart?.total) || last.text.includes("Are you sure?"));

  const send = useCallback(
    async (text: string) => {
      const said = text.trim();
      if (!said || sending.current) return;
      sending.current = true;
      setBusy(true);
      setDraft("");
      setSlipOpen(false);
      add(newMessage("you", said));
      let reply = newMessage("genie");
      add(reply);
      const show = (next: Message) => {
        reply = next;
        setMessages((all) => all.map((m) => (m.id === next.id ? next : m)));
      };
      try {
        for await (const event of sendChat(said, chatId.current)) {
          if (event.name === "session") {
            chatId.current = event.data.id;
            setActiveId(event.data.id);
            sessionStorage.setItem(CHAT_KEY, event.data.id);
          } else show(applyEvent(reply, event));
        }
        if (!reply.text) show({ ...reply, text: "The connection dropped before I could reply. Please send that again.", failed: true });
      } catch (error) {
        if (error instanceof ApiError && error.code === "CHAT_NOT_FOUND") {
          chatId.current = null; // the chat belongs to an earlier login
          setActiveId(null);
          sessionStorage.removeItem(CHAT_KEY);
        }
        show({ ...reply, text: error instanceof ApiError ? error.message : "The connection dropped. Please send that again.", failed: true });
      }
      sending.current = false;
      setBusy(false);
      setListVersion((v) => v + 1); // the chat just used moves to the top of the list
      if (readAloud) speak(reply.text);
    },
    [add, readAloud],
  );

  const loadChat = useCallback((id: string, replace: boolean) => {
    call<{ messages: { role: string; text: string }[] }>("GET", `/chat/${id}`).then(
      (saved) => {
        if (chatId.current !== id) return; // the user moved on while it loaded
        const earlier = saved.messages.map((m) => newMessage(m.role === "user" ? "you" : "genie", m.text));
        setMessages((now) => (replace || !now.length ? earlier : now));
      },
      () => {
        if (chatId.current !== id) return;
        chatId.current = null;
        setActiveId(null);
        sessionStorage.removeItem(CHAT_KEY);
      },
    );
  }, []);

  useEffect(() => {
    if (chatId.current) loadChat(chatId.current, false);
  }, [loadChat]);

  useEffect(() => {
    const narrow = window.matchMedia(NARROW);
    const reset = () => setHistoryOpen(sidebarStartsOpen()); // crossing the breakpoint must not leave the list over the chat
    narrow.addEventListener("change", reset);
    return () => narrow.removeEventListener("change", reset);
  }, []);

  useEffect(() => {
    if (!historyMoved.current) return;
    historyMoved.current = false;
    document.querySelector<HTMLElement>(historyOpen ? ".history-close" : ".history-toggle")?.focus();
  }, [historyOpen]);

  const toggleHistory = (open: boolean) => {
    historyMoved.current = true;
    setHistoryOpen(open);
    // On a wide screen the choice is remembered; a phone always starts on the chat.
    if (!window.matchMedia(NARROW).matches) localStorage.setItem(SIDEBAR_KEY, open ? "open" : "closed");
  };

  /** On a phone the list covers the chat, so it gets out of the way once something is picked. */
  const uncoverChat = () => {
    // toggleHistory rather than setHistoryOpen, so keyboard focus leaves the hidden sidebar too.
    if (window.matchMedia(NARROW).matches) toggleHistory(false);
  };

  /** An earlier chat from the sidebar: its words come back and the next message carries on from them. */
  const openChat = (id: string) => {
    if (sending.current) return;
    chatId.current = id;
    setActiveId(id);
    sessionStorage.setItem(CHAT_KEY, id);
    setMessages([]);
    setSlipOpen(false);
    uncoverChat();
    loadChat(id, true);
  };

  // "Order again" on the orders page arrives here as a message to send once.
  const handed = useRef(false);
  useEffect(() => {
    const say = (location.state as { say?: string } | null)?.say;
    if (say && !handed.current) {
      handed.current = true;
      navigate("/", { replace: true, state: null });
      void send(say);
    }
  }, [location.state, navigate, send]);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [messages, awaitingYes]); // the reply buttons appear after the last message

  const startOver = () => {
    if (sending.current) return;
    chatId.current = null;
    setActiveId(null);
    sessionStorage.removeItem(CHAT_KEY);
    setMessages([]);
    uncoverChat();
  };

  const slip = (
    <Slip
      profile={profile}
      cart={live.cart}
      order={live.order}
      awaitingYes={awaitingYes}
      busy={busy}
      onCart={live.setCart}
      onSay={send}
      onDismissOrder={live.dismissOrder}
    />
  );
  const count = live.cart?.item_count ?? 0;

  return (
    <div className="desk" data-slip={slipOpen ? "open" : "closed"} data-history={historyOpen ? "open" : "closed"}>
      <ChatHistory
        activeId={activeId}
        busy={busy}
        version={listVersion}
        onOpen={openChat}
        onNew={startOver}
        onDeleted={(id) => id === chatId.current && startOver()}
        onClose={() => toggleHistory(false)}
      />
      <main className="chat">
        {!historyOpen && (
          <div className="chat-top">
            <button
              type="button"
              className="history-toggle"
              aria-label="Earlier chats"
              title="Earlier chats"
              aria-expanded="false"
              aria-controls="chat-history"
              onClick={() => toggleHistory(true)}
            >
              <Icon name="menu" />
            </button>
          </div>
        )}
        <div className="messages" aria-live="polite" aria-busy={busy}>
          {messages.length === 0 && <Ideas profile={profile} onPick={send} />}
          {messages.map((m) => (
            <Bubble key={m.id} message={m} working={busy && m.id === messages.at(-1)?.id} />
          ))}
          {awaitingYes && (
            <div className="replies">
              <button type="button" onClick={() => send("Yes")}>
                Yes, place it
              </button>
              <button type="button" onClick={() => send("Make it two")}>
                Make it two
              </button>
              <button type="button" onClick={() => send("Show me something else")}>
                Something else
              </button>
            </div>
          )}
          <div ref={end} />
        </div>
        <Composer draft={draft} busy={busy} onDraft={setDraft} onSend={send} />
        <div className="under">
          {canSpeak && (
            <label>
              <input type="checkbox" checked={readAloud} onChange={(e) => setReadAloud(e.target.checked)} /> Read replies aloud <Bonus what="voice" />
            </label>
          )}
          {messages.length > 0 && (
            <button type="button" className="quiet" disabled={busy} onClick={startOver}>
              New chat
            </button>
          )}
        </div>
      </main>
      <aside>
        <div className="slip-frame">{slip}</div>
      </aside>
      {(count > 0 || live.order) && (
        <button type="button" className="slip-toggle" aria-expanded={slipOpen} onClick={() => setSlipOpen(!slipOpen)}>
          {slipOpen
            ? "Back to chat"
            : count > 0
              ? `${count} ${count === 1 ? "item" : "items"} · ${rupees(live.cart!.total)} · View order`
              : "Track your order"}
        </button>
      )}
    </div>
  );
}

function Bubble({ message, working }: { message: Message; working: boolean }) {
  if (message.from === "update") return <p className="update">{message.text}</p>;
  if (message.from === "you") return <p className="you">{message.text}</p>;
  const { preview, stats } = message;
  return (
    <article className="genie" data-failed={message.failed}>
      <ToolTrace tools={message.tools} />
      {working && !message.text && (
        <p className="working" role="status">
          {message.tools.length ? "Checking the menu" : "Thinking it through"}
        </p>
      )}
      {preview && (
        <section className="preview" aria-label="Order preview">
          <h3>{preview.restaurant_name}</h3>
          <ul className="lines">
            {preview.items.map((i) => (
              <li key={`${i.dish_id}-${i.added_by}`}>
                <VegMark type={i.veg_type} />
                <strong>
                  {i.quantity} × {i.name}
                </strong>
                <span className="price">{rupees(i.line_total)}</span>
              </li>
            ))}
          </ul>
          <p>
            <strong>{rupees(preview.total)}</strong> to {preview.delivery_address}, about {preview.eta_minutes} minutes
          </p>
        </section>
      )}
      {message.text && <Words text={message.text} />}
      {stats && (
        <p className="stats">
          {(stats.latency_ms / 1000).toFixed(1)} s · {stats.tool_calls} tool {stats.tool_calls === 1 ? "call" : "calls"}
          {stats.llm_calls === 0 && " · handled by code, not the model"}
        </p>
      )}
    </article>
  );
}

/** Text with **bold**. Everything else is shown as typed, so model output can never inject markup. */
function Words({ text }: { text: string }) {
  return (
    <p className="words">
      {text.split(/\*\*(.+?)\*\*/g).map((part, i) => (i % 2 ? <strong key={i}>{part}</strong> : <Fragment key={i}>{part}</Fragment>))}
    </p>
  );
}

function Composer({ draft, busy, onDraft, onSend }: { draft: string; busy: boolean; onDraft: (t: string) => void; onSend: (t: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const voice = useDictation((text, final) => {
    onDraft(text);
    if (final && !busy) onSend(text);
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!busy) onSend(draft);
    input.current?.focus();
  };
  return (
    <>
      {voice.problem && (
        <p className="warning" role="alert">
          {voice.problem}
        </p>
      )}
      <form className="composer" onSubmit={submit}>
        <input
          ref={input}
          aria-label="Message to Genie"
          placeholder={voice.listening ? "Listening…" : "Masala dosa for two, no peanuts"}
          value={draft}
          maxLength={1000}
          autoComplete="off"
          onChange={(e) => onDraft(e.target.value)}
        />
        {voice.supported && (
          <button type="button" className="mic" aria-pressed={voice.listening} aria-label={voice.listening ? "Stop listening" : "Speak"} title="Bonus feature: voice input" onClick={voice.toggle}>
            <Icon name="mic" />
          </button>
        )}
        <button className="primary send" aria-label="Send" disabled={busy || !draft.trim()}>
          <Icon name="send" />
        </button>
      </form>
    </>
  );
}

function Ideas({ profile, onPick }: { profile: Profile; onPick: (text: string) => void }) {
  const [ideas, setIdeas] = useState<Suggestions | null>(null);
  useEffect(() => {
    let closed = false;
    call<Suggestions>("GET", "/suggestions").then((s) => !closed && setIdeas(s), () => undefined);
    return () => {
      closed = true;
    };
  }, []);
  return (
    <section className="ideas">
      {ideas && (
        <p className="ideas-eyebrow">
          {ideas.headline} · {profile.city}
          {ideas.weather ? ` · ${ideas.weather}` : ""}
        </p>
      )}
      <h1>
        What are we eating? <Bonus what="suggestions by time and weather" />
      </h1>
      <p>Tell Genie a dish, a mood, a budget or a deadline — or start with one of these.</p>
      <p className="hinglish-hint">
        Hinglish works too: “kuch teekha 300 ke andar, bina moongfali” <Bonus what="Hinglish" />
      </p>
      <ul>
        {ideas?.suggestions.map((idea) => (
          <li key={idea.title}>
            <button type="button" onClick={() => onPick(idea.message)}>
              <strong>{idea.title}</strong>
              <span>{idea.reason}</span>
              {idea.dish && (
                <span className="idea-dish">
                  <VegMark type={idea.dish.veg_type} /> {idea.dish.name}, {rupees(idea.dish.price)}, {idea.dish.eta_minutes} min
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
