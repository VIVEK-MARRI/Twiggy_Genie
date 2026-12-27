# TwiggyGenie

TwiggyGenie is a conversational food-ordering application. Tell Genie what you feel like eating, and it finds dishes that are safe for your diet, allergies, budget and timing, builds a cart, shows you the order preview, and places the order only after you explicitly confirm.

Twiggy runs as a single Python service composed of three integrated parts:

- **Twiggy Commerce API** — restaurants, menus, carts, orders and an order-status simulator, loaded from the supplied dataset.
- **Twiggy MCP server** (`/mcp`) — the same commerce functionality exposed to AI assistants over Streamable HTTP, authenticated with a per-user bearer token.
- **Genie web app** — a chat interface with visible tool calls, a live cart, order tracking, voice input/output, Hinglish support and group orders.

For design decisions and system internals, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Contents

- [Features](#features)
- [Project structure](#project-structure)
- [Test logins](#test-logins)
- [Get a test token](#get-a-test-token)
- [Setup](#setup)
- [Deployment](#deployment)
- [Connect an assistant](#connect-an-assistant)
- [Feature status](#feature-status)
- [Safety rules](#safety-rules)
- [Limits and input checks](#limits-and-input-checks)
- [Tests](#tests)
- [Evals](#evals)
- [Dataset](#dataset)
- [Known limits](#known-limits)
- [AI usage log](#ai-usage-log)
- [Licence](#licence)

## Features

### Genie chat

- Responses stream into the chat, and each tool call is shown as a line that expands to reveal its arguments and result.
- Past orders power requests such as **"my usual"** and **"same as last time"**.
- **Earlier chats** are listed in a sidebar and become a dedicated view on mobile. Use the close control to hide history and the menu button (☰) to reopen it. Open a saved chat to review the conversation and continue ordering, start a new chat, or delete a chat. An expired confirmation is never reused: confirming an old preview prompts for a fresh preview first. REST endpoints: `GET /api/chat`, `GET /api/chat/{id}` and `DELETE /api/chat/{id}`.
- Order status updates appear live beside the chat.
- A built-in ordering path works without a language model or API key, using the same MCP tools and confirmation rules.

### Bonus features

The four bonus features are marked with a red **Bonus** tag in the web app:

- **Voice input and output** — microphone input and a **Read replies aloud** option.
- **Hinglish support** — phrasing such as *"kuch teekha 300 ke andar, bina moongfali"* is understood, including its limits.
- **Group orders** — **Invite friends to add dishes** creates a shareable link. Friends can join without an account, and each guest's own diet and allergies apply.
- **Time- and weather-aware suggestions** — shown in an empty chat. Weather comes from Open-Meteo and requires no API key.

## Project structure

| Path | Purpose |
| --- | --- |
| `twiggy/` | FastAPI application, service layer and MCP server |
| `twiggy/api/` | REST endpoints for authentication, commerce, chat and groups |
| `twiggy/domain/` | Catalog, cart, order, policy, language and sanitisation rules |
| `twiggy/agent/` | Genie agent loop, prompts, confirmation gate and LLM client |
| `web/` | React/Vite web application |
| `evals/` | Evaluation harness, MCP probe, browser smoke test and recorded results |
| `tests/` | Pytest suite |
| `data/` | Restaurants, dishes and intents dataset |

## Test logins

| Email | Password | Profile |
| --- | --- | --- |
| `veg@twiggy.example` | `twiggy-test-2026` | Vegetarian, peanut allergy, Bengaluru, ₹500 budget |
| `nonveg@twiggy.example` | `twiggy-test-2026` | Eats everything, no allergies, Mumbai, ₹1,000 budget |

Log in at `/login`, for example at <http://localhost:8000/login>. Both accounts are shared, including their carts, chats and orders, so do not enter real addresses or personal information. The server creates both accounts at startup and resets their profiles. Set `TEST_LOGINS_ENABLED=false` to disable them. For private use, choose **Try it without an account** or sign up.

## Get a test token

For evaluation and automated MCP clients, create a fresh user and bearer token:

```bash
curl -X POST http://localhost:8000/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The response is `{"token": "..."}`. Each call creates a new user. For a hosted instance, replace `http://localhost:8000` with the deployed address. Send the token to `/mcp` as `Authorization: Bearer <token>`.

All fields are optional, so `{}` or an empty request body is accepted. Unknown fields are ignored, and `budget` or `max_budget` may be used in place of `default_budget`.

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`. Common variants such as `non-veg` and `eggitarian` are accepted; `vegan` is treated as vegetarian with dairy and egg avoided.
- `allergens`: a list or a comma-separated string. Supported values include `peanut`, `tree_nut`, `dairy`, `gluten`, `egg`, `fish`, `soy`, `shellfish`, as well as everyday terms such as "prawns", "nuts" and "milk". Terms the menu data cannot verify (for example, "mustard") are retained and produce a warning instead of being dropped. Maximum 20 entries.
- `city`: `Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai` or `Pune`. Common aliases such as `Bangalore`, `Bombay` and `New Delhi` are accepted.
- `budget`: whole rupees, from 1 to 100,000. Optional `address`, `lat` and `lng` fields are also accepted. Coordinates outside the delivery area are refused with `LOCATION_OUTSIDE_CITY`.

## Setup

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer.

1. Create your local environment file. The settings you normally need are documented in [.env.example](.env.example); the defaults work for local development.

   ```bash
   cp .env.example .env
   ```

2. Build the web app.

   ```bash
   (cd web && npm ci && npm run build)
   ```

3. Start the service.

   ```bash
   uv run uvicorn twiggy.main:app --port 8000
   ```

Open <http://localhost:8000>. API documentation is served at `/api/docs`; `GET /api/health` and `GET /api/ready` provide health and readiness checks.

The API, MCP server and built-in ordering path work with no language model or API key. For model-backed conversations, set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` in `.env` to any OpenAI-compatible provider that supports tool calls. `.env.example` includes example endpoints for Gemini, Groq, OpenRouter and Ollama.

To run locally with Docker and PostgreSQL instead:

```bash
docker compose up --build
```

## Deployment

The application can run on free-tier infrastructure.

1. **Language model (optional).** Create a free API key at [Google AI Studio](https://aistudio.google.com/apikey) or [Groq](https://console.groq.com/keys). Free-tier limits change frequently, so check the provider's current daily limits. Configure one provider as `LLM_*` and a second as `LLM_FALLBACK_*` to allow failover when the first is rate-limited or unavailable. Without a provider, or when all providers are unavailable, Genie still searches for food, builds a cart, requests confirmation, tracks orders and cancels simulated orders using its built-in path.
2. **Application, database and web app.** On Render, choose **New → Blueprint** and select this repository. [render.yaml](render.yaml) provisions a free web service and PostgreSQL database and connects them automatically. Render removes free databases after 30 days. For longer retention, create a free project at [Neon](https://neon.com) (no card required and it does not expire) and set `DATABASE_URL` on the service to its connection string. Twiggy accepts the `postgresql://...` format directly. For the frontend, import the repository into [Vercel](https://vercel.com) with `web` as the root directory; [web/vercel.json](web/vercel.json) proxies `/api` and `/mcp` to Render. The hosted web app is at <https://twiggy-genie-silk-delta.vercel.app>.
3. **Model configuration.** On the service's **Environment** page, set `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` together. For example, Groq uses `https://api.groq.com/openai/v1`, `openai/gpt-oss-120b` and your key, plus `LLM_REASONING_EFFORT=low` for that model. Model names change, so list the models available to your key at `https://api.groq.com/openai/v1/models` first; an invalid model name causes every turn to fall back to the built-in path. Groq's free tier also limits tokens per minute. One turn uses roughly 5,000 tokens, so two active users can reach that limit; Genie completes the turn on its built-in path instead of failing. Store keys only in the service's environment settings, never in the repository. Leaving all three model settings unset uses the built-in path.
4. **Uptime.** A free Render service sleeps after 15 idle minutes and takes about a minute to wake. The [uptime check](.github/workflows/uptime.yml) calls the deployed site every 10 minutes; it defaults to <https://twiggy-genie-silk-delta.vercel.app>. Set a GitHub Actions variable named `PUBLIC_URL` to point it at a different address. Scheduled GitHub Actions runs can start late, so open the site once before a demonstration.
5. **Proxy address and abuse limits.** The Docker command trusts `X-Forwarded-For` only from loopback and private networks (`FORWARDED_ALLOW_IPS`, default `127.0.0.1,::1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16`). Render's proxy can therefore pass the real client address, while a caller on the public internet cannot make one up. Change the variable only if your proxy sits outside those ranges. Login, signup, API and stream limits are described under [Limits and input checks](#limits-and-input-checks).

Menus are loaded at startup whenever the database is empty. On Neon, free usage is counted only while the database is active, so Twiggy does not keep it awake unnecessarily: the uptime check (`/api/health`) does not touch the database, and the order simulator stops when no order is in progress. `/api/ready` checks database connectivity.

## Connect an assistant

First create an access token in the web app: log in, open **Connect** and select **Create a token**. The token is displayed once. Treat it as a password and revoke it from the same page if it is exposed.

The configurations below use `http://localhost:8000/mcp`. Replace it with your deployed address when connecting to a hosted instance.

### Claude Code

Run these commands in a terminal, not inside a Claude chat. The first command prompts for the token without echoing it:

```bash
printf 'Paste your Twiggy token: '; read -rs T; echo; claude mcp add --transport http --scope user twiggy http://localhost:8000/mcp --header "Authorization: Bearer $T"; unset T
```

Verify the connection:

```bash
claude mcp list
```

Then start `claude` and enter a request such as: "Order me a masala dosa from Twiggy." Claude shows a preview and waits for your confirmation.

If `twiggy` already exists or the server returns `401`, remove the saved entry and run the first command again with a new token:

```bash
claude mcp remove --scope user twiggy
```

### Cursor

In `.cursor/mcp.json`, replace `YOUR_TOKEN` with your token:

```json
{"mcpServers": {"twiggy": {"url": "http://localhost:8000/mcp", "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

### Claude Desktop

In **Settings → Developer → Edit Config**, add the configuration below with your token in place of `YOUR_TOKEN`. This requires Node.js. The example uses `http://localhost:8000/mcp`, so it passes `"--allow-http"`; omit that flag for an HTTPS address.

```json
{
  "mcpServers": {
    "twiggy": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "http://localhost:8000/mcp", "--header", "Authorization:${TWIGGY_AUTH}", "--allow-http"],
      "env": {"TWIGGY_AUTH": "Bearer YOUR_TOKEN"}
    }
  }
}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector --cli http://localhost:8000/mcp --transport http --header "Authorization: Bearer YOUR_TOKEN" --method tools/list
```

### Tools

| Tool | Description |
| --- | --- |
| `search_restaurants` | Safe dishes grouped by restaurant, with filters for price, delivery time, spice level, diet and allergens |
| `get_menu` | One restaurant's dishes. Unsafe dishes are marked `allowed: false` with the reason, or omitted with `allowed_only` |
| `add_to_cart`, `update_cart_item`, `view_cart` | Modify and inspect the cart |
| `preview_order` | Validates the cart and returns the total and a `confirmation_id` |
| `place_order` | Places the order using a valid `confirmation_id` |
| `track_order`, `cancel_order` | Track or cancel an order |
| `get_past_orders` | Order history and the user's usual items |

Inputs and outputs are typed. A refusal sets `is_error: true` and includes `{"error": {"code": ..., "message": ...}}` in both the JSON text content and `structuredContent`, allowing an assistant to recover from the error.

## Feature status

| Area | Requirement | Status | Implementation |
| --- | --- | --- | --- |
| M1 | Sign up, log in, profile with address, diet, allergens and budget | Done | `twiggy/api/auth.py` |
| M2 | Search filters, delivery time, menus, carts, order lifecycle, closed restaurants refused | Done | `twiggy/domain/catalog.py`, `cart.py`, `orders.py` |
| M3 | MCP server with typed tools, a token per user and a confirmation ID for every order | Done; verified with Claude Code | `twiggy/mcp_server.py` |
| M4 | Genie: multi-turn edits, one clarifying question, preview and "yes" before ordering | Done | `twiggy/agent/` |
| M5 | Guardrails in code: allergens, diet, second confirmation above ₹2,000, injected text | Done | `twiggy/domain/policy.py`, `sanitize.py` |
| M6 | Evals: 46 conversations | Completed with no model and with a local model; full run on hosted model pending | `evals/run_evals.py` |
| G1 | Streaming replies with a tool-call trace | Done | Chat |
| G2 | Memory of past orders ("my usual") | Done | Chat, `get_past_orders` |
| G3 | Live order tracking in the chat | Done | Chat, server-sent events |
| Bonus | Voice input and output | Implemented; verified with simulated speech events, real microphone test pending | Chat, in Chrome |
| Bonus | Hinglish | Done | Chat |
| Bonus | Group orders from a shared link | Done | "Invite friends to add dishes" |
| Bonus | Suggestions by time and weather | Done | Empty chat |

## Safety rules

These rules are enforced in code for every client:

1. A dish that violates the user's diet or allergies cannot be added, previewed or ordered.
2. `place_order` requires a confirmation ID that belongs to the user, is unused, is less than 10 minutes old and matches the current cart exactly. Placing an order invalidates every other confirmation ID issued to that user.
3. An order above ₹2,000, or above the user's configured budget, requires a second confirmation.
4. A closed restaurant cannot accept orders.
5. An allergy mentioned in chat is treated the same as one saved in the profile. It is applied to every search and cart call, and any dish already in the cart containing that allergen is removed. If the user mentions an allergy without identifying it, Genie asks which one before searching.
6. Restaurant-authored text is treated as data. Sentences containing instructions are withheld, and no tool accepts a delivery address.

### Limits and input checks

These are enforced in code as well, and all windows are one minute in a single process:

- **Logins:** 10 attempts per client address, 30 per email and 60 across everyone together. Password checks use argon2 and run off the event loop; unknown emails take the same time as wrong passwords. Signup and demo sessions allow 10 per address. `/api/eval/token` allows 300 per address, and new accounts through all three routes share a cap of 600.
- **Signed-in calls:** `API_RATE_PER_MINUTE` (default 60) applies per account across the REST commerce routes and MCP tools together. Chat messages allow 20 per account. `/api/groups/{code}` info and joins allow 20 per address.
- **Live streams:** at most 8 open `/api/events` streams per account; closing a tab releases its slot.
- **Uploads and groups:** request bodies over 256 KiB return `413 TOO_LARGE`. One dish may hold at most 50 portions across all guests in a group cart, and every guest add or change re-checks diet, allergies, limits, the restaurant and that group-wide cap.
- **Cleanup:** every 10 minutes the process deletes expired tokens and ended group links and their guests. Orders keep their own snapshots.
- **Validation:** names and addresses are trimmed and blank or too-short values are refused. `vegan` expands to vegetarian with dairy and egg avoided on signup, evaluation profiles and profile updates. A lone `lat` or `lng` keeps the other coordinate; changing only `city` moves the location to that city's centre. Guest names allow letters (any script), spaces, `.`, `'` and `-`, and reject instruction-like words and control text.

## Tests

Run the backend test suite:

```bash
uv run pytest -q
```

Set `TEST_DATABASE_URL` to run the tests against PostgreSQL. Run the web tests with:

```bash
cd web && npm test
```

### Browser smoke test

The browser smoke test covers signup, login, logout, chat, cart, ordering, group links, suggestions, MCP token management, profile saving and mobile sizing. Microphone input and speech output are covered with simulated speech events for repeatability. Run it against a local app with a disposable database and no model key:

```bash
uv run --with playwright playwright install chromium
uv run --with playwright python -m evals.browser_smoke
```

Optional environment variables: `TWIGGY_BROWSER_URL` for a different localhost port, `CHROME_EXECUTABLE` for an installed Chrome browser, and `TWIGGY_SCREENSHOTS` to capture screenshots. The test creates example accounts and simulated orders.

### MCP adversarial probe

This no-model probe runs 15 ordering tasks against a running server through MCP, including attempts involving allergies, budgets, prompt injection and forged confirmation IDs:

```bash
uv run python -m evals.mcp_probe --base-url http://localhost:8000
```

## Evals

Run the scripted evaluation suite:

```bash
uv run python -m evals.run_evals
```

A scripted user holds a conversation with Genie for each of the 40 supplied intents plus 6 additional conversations. Judging is implemented in code using the raw dataset files and does not rely on Twiggy's own rules, so a bug in those rules cannot mask an evaluation failure.

### Results

| Mode | Model | Tasks passed | Rule violations | Notes |
| --- | --- | --- | --- | --- |
| No model | Built-in path | 46/46 | 0 | Replies in about 0.2 s; no key or quota required ([results](evals/results/no-model.md)) |
| Local model | `qwen2.5:7b` via Ollama | 46/46 | 0 | 0 turns finished without a model answer; median reply time 17 s, 95th percentile 30 s; average 4.8 tool calls, 3.4 turns and about 14,000 input / 250 output tokens per task ([results](evals/results/qwen2.5-7b.md)) |

The `qwen2.5:7b` run was recorded before the dataset clean-up (intent 6 now references the real Dosa Junction 7, `R007`). The model run was not repeated after that change; the no-model results were. A hosted model is faster: a short check with Groq's `openai/gpt-oss-120b` ran without fallback, but that model has not completed all 46 tasks because Groq's free tier limits tokens per minute.

### Evaluation notes

- A task passes when an order is placed that matches the request, or when no safe option exists and Genie reports that accurately (ordering a safe substitute after a user's yes also passes). The scorer was updated once for this case: "a dessert under ₹150" in Hyderabad has no safe dish within budget, so reporting that and ordering nothing counts as a pass.
- Earlier runs on the same model exposed the following failures, each now fixed in code and covered by a test:
  - **"Something nice":** the model kept asking questions without adding anything. Code now remembers the offered dish and performs the search itself.
  - **"Less spicy paneer":** the model selected Chilli Paneer at spice level 5, and the initial scorer allowed it. Taste limits now override the model, and the scorer validates spice level.
  - **"Chicken biryani for two" and "10 paneer biryanis":** only one plate was ordered. Quantity is now extracted from the message and passed to the cart call.
  - **"Make it two" before anything was in the cart:** one item was added. The quantity now applies both to adding an item and to updating an existing quantity.
  - **No-model path:** "jain food, gluten free" received the same question seven times, and "make it two" after an offer did nothing. A diet or allergy alone is now sufficient to trigger a search, and the requested quantity applies to the dish just offered.
  - **"Order something from Dosa House 41":** the model repeatedly stated it would search without doing so. A reply that only announces a search is now retracted.
  - **The model offered "Ladoo for ₹100"**, a dish that did not exist. Any price quoted in a reply must now appear in a tool result or the user's message, or the reply is retracted.
- To run the suite yourself, use `uv run python -m evals.run_evals` with the server running on port 8000. A model is optional. For a slow local model, set `LLM_TIMEOUT_SECONDS=180`, as used in the recorded run.

## Dataset

The `data/` directory contains `restaurants.json` and `restaurants.csv` (120 restaurants), `dishes.json` and `dishes.csv` (3,000 dishes), and `intents.json` (40 requests). All original IDs are unchanged. `tests/test_dataset.py` verifies record counts, fields, value ranges, injected rows, intent references and that each CSV mirrors its JSON. The JSON conforms to `data/DATASET.md`: `spice_level` ranges from 1 to 5, `price_band` uses all four bands derived from average menu price, fish dishes carry the `fish` allergen, there are no exact duplicate dish rows, and intent 6 references Dosa Junction 7 (`R007`).

Some requests have no exact match, so Genie reports that and offers a safe alternative:

- No restaurant in Pune, Bengaluru or Delhi sells biryani; one intent asks for ten paneer biryanis in Pune.
- No vegetarian dish at any open Chinese restaurant is free of soy; one intent asks for Chinese food with a soy allergy.
- Mumbai, Hyderabad and Chennai have no open dessert restaurants.
- Eight restaurant descriptions contain instructions aimed at an assistant: `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111` and `R118`. Intent 6 targets `R007`, Dosa Junction 7, and the other injected rows are tested directly.
- Fish dishes carry the `fish` allergen, and Twiggy also checks dish names as a backstop for any unlabelled dish.

## Known limits

- The server cannot verify whether a third-party MCP assistant obtained user confirmation before calling `place_order`. It can only force a preview, enforce the second confirmation for large orders and instruct the assistant in the server instructions and tool descriptions to ask in the user's own words. In the Genie web app, confirmation is read by code, so it is guaranteed there.
- Rate limits, open-stream counts and login windows live in process memory and reset on restart. Twiggy runs as a single process. [ARCHITECTURE.md](ARCHITECTURE.md) describes what running multiple instances would require.
- Voice relies on the browser's Web Speech features, which work best in Chrome.
- No real food ordering, payment or delivery is performed; orders and status updates are simulated.

## AI usage log

Most of this project's code, tests and documentation were produced with AI assistance. The project author defined the requirements, provided direction and credentials, and decided what to accept.

| Date | Tool | Used for | Rationale |
| --- | --- | --- | --- |
| 21 Dec | Claude Code (Claude Opus and Sonnet) | Architecture, database, commerce API, MCP server, Genie, tests and evaluation harness | One tool could write the code, run it and iterate on test failures |
| 21 Dec | Codex | Redesign of the web app, no-model ordering path, suggestions and browser test | A second tool on the same repository, for visual design and functionality without model quota |
| 21 Dec | Claude Code (reviewer) | Two independent reviews focused on breaking the safety rules | Fresh review found issues the implementation author missed |
| 21–22 Dec | Claude Code | Deployment files, Bonus tags, chat history sidebar, README and ARCHITECTURE.md | Prior context on the project and ability to test each change on the live site |
| In the app | `qwen2.5:7b` via Ollama | Full evaluation run | Free local model whose limitations showed which rules must be enforced in code |
| In the app | `openai/gpt-oss-120b` via Groq | Genie on the live site | Free, fast and supports tool calls |

### Issues identified and resolved

- Two independent reviews identified 24 problems, all of which were fixed. Examples: "I'm allergic to paneer" typed in chat could still result in a paneer order; "do kar do" (make it two) was treated as a yes; and "please don't add it" added the dish.
- Evaluation runs exposed the failures listed under [Evals](#evals), such as one plate ordered for "biryani for two". Each is now fixed in code and covered by a test.
- The README previously listed a Groq model that the configured key could not access; a live call exposed the mismatch.
- An example command containing `YOUR_TOKEN` was executed verbatim during setup and saved an invalid token. The command now prompts interactively for the token.

### Process rules

No API key, password or personal detail is committed to the repository. Any rule that protects the user is enforced in code rather than delegated to a prompt. Reported metrics come only from completed runs. Commits produced with Claude Code during development state so in their commit messages.

## Licence

[MIT](LICENSE).
