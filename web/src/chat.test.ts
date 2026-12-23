import { expect, test } from "vitest";
import { readEvents } from "./api";
import { applyEvent, describeTool, newMessage } from "./chat";

function stream(bytes: Uint8Array, size: number) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (let i = 0; i < bytes.length; i += size) controller.enqueue(bytes.slice(i, i + size));
      controller.close();
    },
  });
}

test("events survive any chunking, including inside a rupee sign", async () => {
  const text = 'event: text\ndata: {"delta":"₹300"}\n\nevent: done\ndata: {"tool_calls":1}\n\n';
  for (const size of [1, 2, 7, 500]) {
    const seen = [];
    for await (const event of readEvents(stream(new TextEncoder().encode(text), size))) seen.push(event);
    expect(seen).toEqual([
      { name: "text", data: { delta: "₹300" } },
      { name: "done", data: { tool_calls: 1 } },
    ]);
  }
});

test("retract removes exactly the words that were taken back", () => {
  let message = newMessage("genie", "Hello. ");
  message = applyEvent(message, { name: "text", data: { delta: "Added 🍛!" } });
  message = applyEvent(message, { name: "retract", data: { characters: 8 } });
  expect(message.text).toBe("Hello. ");
});

test("a tool call is described in plain words", () => {
  const start = { id: "1", name: "search_restaurants", by: "model", arguments: { query: "dosa", max_price: 300, avoid_allergens: ["tree_nut"] } };
  let message = applyEvent(newMessage("genie"), { name: "tool_start", data: start });
  message = applyEvent(message, { name: "tool_end", data: { id: "1", ok: true, result: { match: "exact", restaurants: [{}] } } });
  expect(describeTool(message.tools[0]!)).toBe("Searched “dosa”, under ₹300, no tree nut: 1 place found");
});
