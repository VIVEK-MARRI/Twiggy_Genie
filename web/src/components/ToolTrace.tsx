import { useState } from "react";
import { describeTool, type ToolCall } from "../chat";

/** What Genie did, one readable line per tool call. Opening a line shows the exact call and result. */
export function ToolTrace({ tools }: { tools: ToolCall[] }) {
  const [open, setOpen] = useState<string | null>(null);
  if (tools.length === 0) return null;
  return (
    <ol className="trace" aria-label="What Genie did">
      {tools.map((tool) => {
        const state = tool.ok === undefined ? "running" : tool.ok ? "ok" : "refused";
        return (
          <li key={tool.id} data-state={state}>
            <button type="button" aria-expanded={open === tool.id} onClick={() => setOpen(open === tool.id ? null : tool.id)}>
              <span>{describeTool(tool)}</span>
              {tool.ok === false && <em>{tool.error?.message}</em>}
            </button>
            {open === tool.id && (
              <div className="trace-detail">
                <p>
                  Tool <code>{tool.name}</code>, called by {tool.by === "code" ? "the app" : "the model"}
                  {tool.ms !== undefined && `, ${tool.ms} ms`}
                </p>
                <pre>{JSON.stringify({ arguments: tool.arguments, result: tool.result ?? tool.error }, null, 2)}</pre>
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
