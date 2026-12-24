import { useEffect, useState } from "react";
import { type ApiError, call, type TokenInfo } from "../api";

export function ConnectPage() {
  const [tokens, setTokens] = useState<TokenInfo[]>([]);
  const [fresh, setFresh] = useState("");
  const [freshId, setFreshId] = useState("");
  const [creating, setCreating] = useState(false);
  const [problem, setProblem] = useState("");
  const load = () => call<TokenInfo[]>("GET", "/tokens").then(setTokens, (e: ApiError) => setProblem(e.message));
  useEffect(() => {
    void load();
  }, []);

  const create = () => {
    setCreating(true);
    setProblem("");
    return call<{ token: string; info: TokenInfo }>("POST", "/tokens", { label: "AI assistant" }).then(
      (r) => {
        setFresh(r.token);
        setFreshId(r.info.id);
        void load();
      },
      (e: ApiError) => setProblem(e.message),
    ).finally(() => setCreating(false));
  };
  const revoke = async (id: string) => {
    try {
      await call("DELETE", `/tokens/${id}`);
      if (id === freshId) { setFresh(""); setFreshId(""); }
      await load();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Could not revoke that token. Try again.");
    }
  };
  const url = `${location.origin}/mcp`;
  const token = fresh || "YOUR_TOKEN";
  const local = location.hostname === "localhost" || location.hostname === "127.0.0.1";
  const desktop = {
    mcpServers: {
      twiggy: {
        command: "npx",
        args: ["-y", "mcp-remote", url, "--header", "Authorization:${TWIGGY_AUTH}", ...(local ? ["--allow-http"] : [])],
        env: { TWIGGY_AUTH: `Bearer ${token}` },
      },
    },
  };
  const cursor = { mcpServers: { twiggy: { url, headers: { Authorization: `Bearer ${token}` } } } };

  return (
    <main className="page page-connect">
      <h1>Connect your AI assistant</h1>
      <p>
        Twiggy is an MCP server with ten tools. Add it to Claude Desktop, Cursor or any compatible assistant with a personal token — your
        diet, allergies, budget and confirmation rules travel with you, and the cart on this page updates live.
      </p>
      {problem && <p className="warning">{problem}</p>}
      <h2>Your access token</h2>
      {fresh ? (
        <>
          <p>Copy it now — it appears only once and lets an assistant order on your account.</p>
          <Snippet text={fresh} />
        </>
      ) : (
        <button type="button" className="primary" onClick={create} disabled={creating}>
          {creating ? "Creating…" : "Create a token"}
        </button>
      )}
      {tokens.length > 0 && (
        <ul className="tokens">
          {tokens.map((t) => (
            <li key={t.id}>
              <span>
                {t.label} · created {new Date(t.created_at).toLocaleDateString("en-IN", { dateStyle: "medium" })}
              </span>
              <button type="button" className="quiet" onClick={() => revoke(t.id)}>
                Revoke
              </button>
            </li>
          ))}
        </ul>
      )}
      <h2>Claude Desktop</h2>
      <p>Open Settings → Developer → Edit Config, paste this and restart Claude.</p>
      <Snippet text={JSON.stringify(desktop, null, 2)} />
      <h2>Cursor</h2>
      <p>
        Save this as <code>.cursor/mcp.json</code> in your project.
      </p>
      <Snippet text={JSON.stringify(cursor, null, 2)} />
      <h2>Other MCP clients</h2>
      <p>Point any Streamable HTTP client at the address below and send your token as a Bearer header.</p>
      <Snippet text={url} />
    </main>
  );
}

function Snippet({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  return (
    <div className="snippet">
      <pre tabIndex={0}>{text}</pre>
      <button
        type="button"
        onClick={() =>
          navigator.clipboard?.writeText(text).then(() => {
            setCopyError(false);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          }).catch(() => setCopyError(true))
        }
      >
        {copied ? "Copied" : copyError ? "Select text to copy" : "Copy"}
      </button>
    </div>
  );
}
