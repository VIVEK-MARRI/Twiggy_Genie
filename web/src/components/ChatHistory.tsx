import { useEffect, useState } from "react";
import { call } from "../api";
import { Icon } from "./Icon";

export type SavedChat = { id: string; title: string; created_at: string };

/** "Today", "Yesterday" or the date: when a chat was started. */
export function startedOn(iso: string, now = new Date()): string {
  const day = (d: Date) => Math.floor(new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() / 86_400_000);
  const then = new Date(iso);
  const age = day(now) - day(then);
  if (age <= 0) return "Today";
  if (age === 1) return "Yesterday";
  return then.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

type Props = {
  activeId: string | null;
  busy: boolean;
  /** Changes whenever the list may have changed, so it is fetched again. */
  version: number;
  onOpen: (id: string) => void;
  onNew: () => void;
  onDeleted: (id: string) => void;
  onClose: () => void;
};

export function ChatHistory({ activeId, busy, version, onOpen, onNew, onDeleted, onClose }: Props) {
  const [chats, setChats] = useState<SavedChat[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);

  useEffect(() => {
    let closed = false;
    call<{ chats: SavedChat[] }>("GET", "/chat").then(
      (saved) => {
        if (closed) return;
        setChats(saved.chats);
        setFailed(false);
      },
      () => !closed && setFailed(true),
    );
    return () => {
      closed = true;
    };
  }, [version]);

  const remove = async (id: string) => {
    setConfirming(null);
    try {
      await call("DELETE", `/chat/${id}`);
      setChats((now) => now?.filter((c) => c.id !== id) ?? null);
      onDeleted(id);
    } catch {
      setFailed(true);
    }
  };

  return (
    <nav className="history" id="chat-history" aria-label="Your chats">
      <div className="history-top">
        <button type="button" className="history-new" disabled={busy} onClick={onNew}>
          New chat
        </button>
        <button type="button" className="history-close" aria-label="Close sidebar" title="Close sidebar" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      {failed && <p className="history-note">We couldn’t load your chats. Try again in a moment.</p>}
      {chats && chats.length === 0 && !failed && (
        <p className="history-note">No saved chats yet. Every conversation lands here so you can pick it up later.</p>
      )}
      <ul>
        {chats?.map((chat) => (
          <li key={chat.id} data-active={chat.id === activeId}>
            {confirming === chat.id ? (
              <span className="history-confirm">
                Delete this chat?
                <button type="button" onClick={() => void remove(chat.id)}>
                  Delete
                </button>
                <button type="button" className="quiet" onClick={() => setConfirming(null)}>
                  Keep
                </button>
              </span>
            ) : (
              <>
                <button
                  type="button"
                  className="history-open"
                  disabled={busy}
                  aria-current={chat.id === activeId ? "true" : undefined}
                  onClick={() => onOpen(chat.id)}
                >
                  <strong>{chat.title}</strong>
                  <span>{startedOn(chat.created_at)}</span>
                </button>
                <button
                  type="button"
                  className="history-delete"
                  aria-label={`Delete chat: ${chat.title}`}
                  disabled={busy}
                  onClick={() => setConfirming(chat.id)}
                >
                  <Icon name="trash" />
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}
