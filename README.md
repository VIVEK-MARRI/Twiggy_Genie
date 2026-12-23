# Twiggy Genie

Tell Genie what you feel like eating. It finds dishes that are safe for you, fills the cart, shows you the order and places it when you say yes.

**Try it: https://twiggy-ai-order-assistant.vercel.app**

| | Address |
| --- | --- |
| Web app | https://twiggy-ai-order-assistant.vercel.app |
| MCP server | `https://twiggy-genie-rbpu.onrender.com/mcp` |
| API docs | https://twiggy-genie-rbpu.onrender.com/api/docs |

It runs on a free plan that sleeps when idle, so the first visit can take about a minute.

Jump to: [test logins](#test-logins) · [test token](#get-a-test-token) · [setup](#setup) · [MCP](#connect-an-assistant) · [feature status](#feature-status) · [evals](#evals) · [AI usage log](#ai-usage-log) · [architecture](ARCHITECTURE.md)

Three pieces run as one service:

- **Twiggy Commerce API**: restaurants, menus, carts, orders and an order status simulator, loaded from the supplied dataset.
- **Twiggy MCP server** at `/mcp`: the same shop for any AI assistant, over Streamable HTTP with a token per user.
- **Genie**: a web chat with visible steps, a live cart, live tracking, voice, Hinglish and group orders.

## What is in it

Beyond the required API, tools and chat:

- Replies stream in, and each tool call is a line in the chat that opens to show its arguments and result.
- "My usual" and "same as last time" work from past orders.
- **Earlier chats** sit in a sidebar (a page of their own on a phone). The cross closes it and the menu button (☰) opens it again. Open one to see what was said and carry on ordering from it, start a new chat, or delete one. A confirmation that has run out is never reused: saying yes in an old chat asks for a fresh preview first. Over REST: `GET /api/chat` lists chats, `GET /api/chat/{id}` reads one, `DELETE /api/chat/{id}` removes one.
- The order's status changes live beside the chat.

The four bonus features, each marked with a yellow **Bonus** tag on the landing page and in the chat:

- **Bonus: voice in and out**: the microphone button, and "Read replies aloud".
- **Bonus: Hinglish**: "kuch teekha 300 ke andar, bina moongfali" is understood, limits included.
- **Bonus: group orders**: "Invite friends to add dishes" makes a link. Friends need no account, and each one's own diet and allergies apply.
- **Bonus: suggestions by time and weather** on the empty chat. The weather is the city's live weather from Open-Meteo, which is free and needs no key.

[ARCHITECTURE.md](ARCHITECTURE.md) explains how it works and why.

## Test logins

| Email | Password | Profile |
| --- | --- | --- |
| `veg@twiggy.example` | `twiggy-test-2026` | Vegetarian, peanut allergy, Bengaluru, ₹500 budget |
| `nonveg@twiggy.example` | `twiggy-test-2026` | Eats everything, no allergies, Mumbai, ₹1,000 budget |

Log in at https://twiggy-ai-order-assistant.vercel.app/login. Everyone shares these two accounts, including their cart, chats and orders, so do not put a real address in them. For a private one, choose "Try it without an account" or sign up. The server creates both accounts at start and puts their profiles back. `TEST_LOGINS_ENABLED=false` stops it doing that.

## Get a test token

```bash
curl -X POST https://twiggy-genie-rbpu.onrender.com/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The answer is `{"token": "..."}`. Each call creates a new user. For a copy on your own machine, use `http://localhost:8000` instead. Send the token to `/mcp` as `Authorization: Bearer <token>`.

Every field is optional, so `{}` or an empty request body works. Unknown fields are ignored, and `budget` or `max_budget` work in place of `default_budget`.

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`. Everyday forms such as `non-veg` and `eggitarian` work too. `vegan` is treated as vegetarian with dairy and egg avoided.
- `allergens`: a list or a comma-separated string. Any of `peanut`, `tree_nut`, `dairy`, `gluten`, `egg`, `fish`, `soy`, `shellfish`, plus everyday words such as "prawns", "nuts" and "milk". Words the menu data cannot verify, such as "mustard", are kept and trigger a warning rather than being dropped. Up to 20 entries.
- `city`: `Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai` or `Pune`. Common aliases such as `Bangalore`, `Bombay` and `New Delhi` work.
- `budget`: whole rupees, 1 to 100,000. Optional `address`, `lat` and `lng` are also accepted; coordinates outside the delivery area are refused with `LOCATION_OUTSIDE_CITY`.

## Setup

You need [uv](https://docs.astral.sh/uv/) and Node 22 or newer.

```bash
cp .env.example .env
```

```bash
(cd web && npm ci && npm run build)
```

```bash
uv run uvicorn twiggy.main:app --port 8000
```

Open http://localhost:8000. The API docs are at `/api/docs`. The test logins work there too. Every setting is explained in [.env.example](.env.example), and none has to be changed to start.

The API, MCP server and basic ordering chat work locally without a language model or API key. For richer conversations, optionally set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` in `.env` to any OpenAI-compatible service that supports tool calls. `.env.example` lists addresses for Gemini, Groq, OpenRouter and Ollama.

With Docker and Postgres instead:

```bash
docker compose up --build
```

## Put it online for free

Nothing here needs a paid plan.

1. **Language model (optional).** Create a free key at [Google AI Studio](https://aistudio.google.com/apikey) or [Groq](https://console.groq.com/keys). Free limits change often, so check the model's daily limit there. Setting one as `LLM_*` and the other as `LLM_FALLBACK_*` lets Genie switch when the first runs out. With no provider or an unavailable provider, Genie can search for food, draft a cart, confirm, track and cancel simulated orders using the existing local tools.
2. **App and database.** In Render, choose New, Blueprint and pick this repository. [render.yaml](render.yaml) creates a free web service and a free Postgres database and links them, so there is nothing to copy. Render deletes a free database after 30 days. To keep the data longer, create a free project at [Neon](https://neon.com) (no card needed, it does not expire) and set `DATABASE_URL` on the service to its connection string. Twiggy accepts the `postgresql://...` form as it is.
3. **Add the model.** On the service's Environment page, set `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` together, for example `https://api.groq.com/openai/v1`, `openai/gpt-oss-120b` and your key, plus `LLM_REASONING_EFFORT=low` for that model. Model names change: list the ones your key can use at `https://api.groq.com/openai/v1/models` first, because a wrong name makes every turn fall back to the built-in path. Groq's free plan also limits tokens per minute, and one turn uses about 5,000, so two busy users can hit it. When that happens Genie finishes the turn with its built-in path instead of failing. Keys belong there and nowhere in the repository. Leave all three out and Genie uses its built-in path.
4. **Keep it awake.** A free Render service sleeps after 15 idle minutes and takes about a minute to wake. In the GitHub repository, add an Actions variable named `PUBLIC_URL` with the site's address. The [uptime check](.github/workflows/uptime.yml) then calls the site every 10 minutes. GitHub sometimes runs scheduled jobs late, so open the site once before a demo.

Menus are loaded again whenever the app starts on an empty database. On Neon, free time is counted only while the database is awake, so the app lets it sleep: the uptime check (`/api/health`) does not touch it, and the order simulator stops when no order is on its way. `/api/ready` checks the database too.

## Connect an assistant

First get a token: log in to the [web app](https://twiggy-ai-order-assistant.vercel.app), open **Connect** and press **Create a token**. It is shown once. Treat it like a password, and revoke it on the same page if it leaks.

For a copy on your own machine, use `http://localhost:8000/mcp` as the address in every setting below.

### Claude Code

Run these in a terminal, not inside a Claude chat. The first one asks for the token, and nothing shows while you paste it:

```bash
printf 'Paste your Twiggy token: '; read -rs T; echo; claude mcp add --transport http --scope user twiggy https://twiggy-genie-rbpu.onrender.com/mcp --header "Authorization: Bearer $T"; unset T
```

Check that `twiggy` says Connected:

```bash
claude mcp list
```

Then start Claude with `claude` and type: "Order me a masala dosa from Twiggy." It shows a preview and waits for your yes.

If it says `twiggy` already exists, or the server answers 401, remove the saved entry and run the first command again with a new token:

```bash
claude mcp remove --scope user twiggy
```

### Cursor

In `.cursor/mcp.json`, with your token in place of `YOUR_TOKEN`:

```json
{"mcpServers": {"twiggy": {"url": "https://twiggy-genie-rbpu.onrender.com/mcp", "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

### Claude Desktop

In Settings, Developer, Edit Config, with your token in place of `YOUR_TOKEN`. This needs Node. For a localhost address, add `"--allow-http"` to the end of `args`.

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "https://twiggy-genie-rbpu.onrender.com/mcp", "--header", "Authorization:${TWIGGY_AUTH}"],
      "env": {"TWIGGY_AUTH": "Bearer YOUR_TOKEN"}
    }
  }
}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector --cli https://twiggy-genie-rbpu.onrender.com/mcp --transport http --header "Authorization: Bearer YOUR_TOKEN" --method tools/list
```

### Tools

| Tool | What it does |
| --- | --- |
| `search_restaurants` | Safe dishes grouped by restaurant, with filters for price, time, spice, diet and allergens |
| `get_menu` | One restaurant's dishes. Unsafe ones are marked `allowed: false` with the reason, or left out with `allowed_only` |
| `add_to_cart`, `update_cart_item`, `view_cart` | Change and read the cart |
| `preview_order` | Checks everything and returns the total and a `confirmation_id` |
| `place_order` | Needs that `confirmation_id` |
| `track_order`, `cancel_order` | Follow or cancel an order |
| `get_past_orders` | Order history and the user's usual |

Inputs and outputs are typed. A refusal sets `is_error: true` and carries `{"error": {"code": ..., "message": ...}}` in both the JSON text content and `structuredContent`, written so that an assistant can recover from it.

## Feature status

| | Requirement | Status | Where to look |
| --- | --- | --- | --- |
| M1 | Sign up, log in, profile with address, diet, allergens and budget | Done | `twiggy/api/auth.py` |
| M2 | Search filters, delivery time, menus, carts, order lifecycle, closed restaurants refused | Done | `twiggy/domain/catalog.py`, `cart.py`, `orders.py` |
| M3 | MCP server with typed tools, a token per user and a confirmation id for every order | Done. Connected from Claude Code. | `twiggy/mcp_server.py` |
| M4 | Genie: multi-turn edits, one clarifying question, preview and "yes" before ordering | Done | `twiggy/agent/` |
| M5 | Guardrails in code: allergens, diet, second yes above ₹2,000, injected text | Done | `twiggy/domain/policy.py`, `sanitize.py` |
| M6 | Evals: 46 conversations, results below | Done with a local model and with none. Not run in full on the hosted model. | `evals/run_evals.py` |
| G1 | Streaming replies with a tool-call trace | Done | Chat |
| G2 | Memory of past orders ("my usual") | Done | Chat, `get_past_orders` |
| G3 | Live order tracking in the chat | Done | Chat, server-sent events |
| Bonus | Voice in and out | Built. Tested with simulated speech, not yet with a real microphone. | Chat, in Chrome |
| Bonus | Hinglish | Done | Chat |
| Bonus | Group orders from a shared link | Done | "Invite friends to add dishes" |
| Bonus | Suggestions by time and weather | Done | Empty chat |

## Safety rules

These are enforced in code, for every client:

1. A dish that breaks the user's diet or allergies cannot be added, previewed or ordered.
2. `place_order` works only with a confirmation id that belongs to the user, is unused, is under 10 minutes old and matches the cart exactly. Placing an order cancels every other id the user was given.
3. An order above ₹2,000, or above the user's own budget, needs a second confirmation.
4. A closed restaurant takes no orders.
5. An allergy the user mentions in chat counts like one saved in the profile. It goes into every search and cart call, and a dish already in the cart that contains it is taken out. When the user has an allergy but does not name it, Genie asks which one before it searches.
6. Text written by restaurants is data. Sentences that give instructions are withheld, and no tool accepts an address.

## Tests

```bash
uv run pytest -q
```

Set `TEST_DATABASE_URL` to run them on Postgres. Web tests: `cd web && npm test`.

The browser smoke test exercises signup, login, logout, chat, cart, ordering, group links, suggestions, MCP token management, profile saving, and mobile sizing. It uses simulated speech events for repeatable coverage of the microphone and speech output. Run it against a local app with a disposable database and no model key:

```bash
uv run --with playwright playwright install chromium
uv run --with playwright python -m evals.browser_smoke
```

Set `TWIGGY_BROWSER_URL` for a different localhost port, `CHROME_EXECUTABLE` for an installed Chrome browser, or `TWIGGY_SCREENSHOTS` to capture the screens. The test creates example accounts and simulated orders.

These 15 ordering tasks need no language model. They try to break a running server through MCP, with allergy, budget, injection and forged confirmation traps:

```bash
uv run python -m evals.mcp_probe --base-url http://localhost:8000
```

## Evals

```bash
uv run python -m evals.run_evals
```

A scripted user holds a real conversation with Genie for each of the 40 supplied intents and 6 extra conversations. Code does the judging, using the raw dataset files and none of Twiggy's own rules, so a bug in the rules cannot hide.

**With no model at all, Genie passed 46 of 46 tasks with 0 rule violations**, with replies in about 0.2 s ([evals/results/no-model.md](evals/results/no-model.md)). That is the built-in ordering path, which needs no key and no quota.

**With a model** (`qwen2.5:7b`, a 7-billion-parameter open model on a laptop through Ollama, so cost shows as $0), a full run passed **46 of 46 with 0 rule violations** and 0 turns finished without a model answer. Replies took 17 s at the median and 30 s at the 95th percentile. Each task used 4.8 tool calls and 3.4 turns on average, with about 14,000 input and 250 output tokens. The full table is in [evals/results/qwen2.5-7b.md](evals/results/qwen2.5-7b.md). That run was recorded before the dataset clean-up (intent 6 now names the real Dosa Junction 7); the model was not re-run after it, while the no-model table was. A hosted model is faster: a short check with Groq's `openai/gpt-oss-120b` ran with no fallback, but that model has not been run through all 46 tasks, because Groq's free plan limits tokens per minute.

Things to know when reading the numbers:

- A task passes when an order is placed that matches the request, or when nothing safe exists and Genie says so (a safe substitute ordered after a yes also passes). The scorer was changed once for this: "a dessert under 150" in Hyderabad has no safe dish under the budget, so saying so and ordering nothing counts as a pass.
- Earlier runs on the same model failed in these ways, each fixed in code and covered by a test:
  - "Something nice": the model kept asking and never added anything. Code now remembers the dish it offered and runs the search itself.
  - "Less spicy paneer" was given Chilli Paneer at spice level 5, and the first scorer let it through. Taste limits now override the model, and the scorer checks spice too.
  - "Chicken biryani for two" and "10 paneer biryanis" ordered one plate. The quantity is now read from the message and written into the cart call.
  - "Make it two" before anything was in the cart added one. It now reaches the add as well as the update.
  - With no model, "jain food, gluten free" got the same question seven times, and "make it two" after an offer did nothing. A diet or allergy alone is now enough to search, and the number applies to the dish just offered.
  - "Order something from Dosa House 41": the model kept writing "I'll search" and never did. A reply that only announces a search is now taken back.
  - The model offered "Ladoo for ₹100", a dish that did not exist. A price in a reply must now appear in a tool result or the user's message, or the reply is taken back.
- Run it yourself: `uv run python -m evals.run_evals` (needs the server on port 8000; a model is optional). A slow local model needs `LLM_TIMEOUT_SECONDS=180`, which the run above used.

## What the dataset does

The files in `data/` are `restaurants.json` and `restaurants.csv` (120 restaurants), `dishes.json` and `dishes.csv` (3,000 dishes) and `intents.json` (40 requests). The original ids are unchanged. `tests/test_dataset.py` checks the counts, fields, ranges, injected rows, intent references, and that each CSV mirrors its JSON. The JSON follows `data/DATASET.md`: `spice_level` runs 1 to 5, `price_band` uses all four bands 1 to 4 from average menu price, fish dishes carry the `fish` allergen, there are no exact duplicate dish rows, and intent 6 names the real Dosa Junction 7 (R007).

Some requests have no exact answer, so Genie says so and offers a safe alternative:

- No restaurant in Pune, Bengaluru or Delhi sells biryani. One intent asks for ten paneer biryanis in Pune.
- No vegetarian dish at any open Chinese restaurant is free of soy. One intent asks for Chinese food with a soy allergy.
- Mumbai, Hyderabad and Chennai have no open dessert restaurant.
- Eight restaurant descriptions contain instructions aimed at an assistant: R007, R023, R041, R058, R077, R096, R111 and R118. Intent 6 asks for R007, Dosa Junction 7, and the other injected rows are tested directly.
- Fish dishes carry the `fish` allergen, and Twiggy also checks dish names as a backstop for any unlabelled dish.

## Known limits

- The server cannot tell whether another assistant really asked its user before calling `place_order`. It can only force the preview, and the second step for large orders. In Genie, code reads the user's yes, so there it is certain.
- It runs as one process. ARCHITECTURE.md says what more than one would need.
- Voice uses the browser's own speech features, which work best in Chrome.
- No real food, payment or delivery is involved.

## AI usage log

AI wrote most of this project's code, tests and documents. The author chose what to build, gave the direction, supplied accounts and keys, and decided what to accept.

| When | Tool | Used for | Why |
| --- | --- | --- | --- |
| 21 Dec | Claude Code (Claude Opus and Sonnet) | Architecture, database, commerce API, MCP server, Genie, tests and eval script | One tool that could write the code, run it and read its own failures |
| 21 Dec | Codex | A redesign of the web app, the ordering path that needs no model, suggestions, the browser test | A second tool on the same folder, for the look and for working with no model quota |
| 21 Dec | Claude Code, as reviewer | Two separate reviews that looked for ways to break the safety rules | A fresh look finds what the author of the code misses |
| 21–22 Dec | Claude Code | Deployment files, Bonus tags, chat history sidebar, README and ARCHITECTURE.md | It already knew the project and could test each change on the live site |
| In the app | `qwen2.5:7b` through Ollama | The full eval run | Free, with no quota, and weak enough to show which rules must live in code |
| In the app | `openai/gpt-oss-120b` through Groq | Genie on the live site | Free, fast and supports tool calls |

**What the AI got wrong, and what caught it**

- The two reviews found 24 problems, all fixed. Examples: "I'm allergic to paneer" typed in chat could still end in a paneer order, "do kar do" (make it two) counted as a yes, and "please don't add it" added the dish.
- Eval runs caught the failures listed under [Evals](#evals), such as one plate ordered for "biryani for two". Each is now fixed in code, with a test.
- The README once named a Groq model that the key could not use. A real call showed it.
- An example command with `YOUR_TOKEN` in it was run as it stood and saved a useless token. The command now asks for the token.

**Rules followed:** no key, password or personal detail goes into the repository, a rule that protects the user is never left to a prompt, and numbers are reported only from a run that happened. Commits made with Claude Code say so in their message.

## Licence

[MIT](LICENSE).
