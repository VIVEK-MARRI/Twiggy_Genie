# TwiggyGenie

[![CI](https://github.com/VIVEK-MARRI/Twiggy_Genie/actions/workflows/ci.yml/badge.svg)](https://github.com/VIVEK-MARRI/Twiggy_Genie/actions/workflows/ci.yml)
[![Live demo](https://img.shields.io/badge/live-demo-FFB400?style=flat-square&logo=vercel&logoColor=black)](https://twiggy-genie-silk-delta.vercel.app)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?style=flat-square&logo=typescript&logoColor=white)](https://www.typescriptlang.org)
[![MCP](https://img.shields.io/badge/MCP-10_typed_tools-000000?style=flat-square)](https://modelcontextprotocol.io)
[![Licence](https://img.shields.io/badge/licence-MIT-green?style=flat-square)](LICENSE)

TwiggyGenie is a conversational food-ordering application. Tell Genie what you feel like eating, and it finds dishes that are safe for your diet, allergies, budget and timing, builds a cart, shows you the order preview, and places the order only after you explicitly confirm.

Twiggy runs as a single Python service composed of three integrated parts:

- **Twiggy Commerce API** — restaurants, menus, carts, orders and an order-status simulator, loaded from the supplied dataset.
- **Twiggy MCP server** (`/mcp`) — the same commerce functionality exposed to AI assistants over Streamable HTTP, authenticated with a per-user bearer token.
- **Genie web app** — a chat interface with visible tool calls, a live cart, order tracking, voice input/output, Hinglish support and group orders.

For design decisions and system internals, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Features

- **Conversational ordering** — replies stream into the chat, every tool call is shown, and orders are placed only after an explicit yes.
- **Safety in code, not prompts** — diet, allergies, budgets, closed restaurants and the confirmation gate are enforced by ordinary code for every client.
- **Bonus features** (marked with a red **Bonus** tag in the app): voice input and output, Hinglish, group orders from a shared link, and time- and weather-aware suggestions.
- **Works without a model** — a built-in ordering path uses the same tools and rules when no language model is configured or its quota runs out.

## Test logins

| Email | Password | Profile |
| --- | --- | --- |
| `veg@twiggy.example` | `twiggy-test-2026` | Vegetarian, peanut allergy, Bengaluru, ₹500 budget |
| `nonveg@twiggy.example` | `twiggy-test-2026` | Eats everything, no allergies, Mumbai, ₹1,000 budget |

Log in at `/login`, for example at <http://localhost:8000/login>. Both accounts are shared, including their carts, chats and orders, so do not enter real addresses or personal information. The server creates both accounts at startup and resets their profiles. Set `TEST_LOGINS_ENABLED=false` to disable them.

## Get a test token

For evaluation and automated MCP clients, create a fresh user and bearer token:

```bash
curl -X POST http://localhost:8000/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

The response is `{"token": "..."}`. Each call creates a new user; replace `http://localhost:8000` with the deployed address for a hosted instance, and send the token to `/mcp` as `Authorization: Bearer <token>`. All fields are optional; `diet` accepts `veg`, `jain`, `eggetarian`, `nonveg` and common variants (`vegan` becomes vegetarian with dairy and egg avoided), `city` accepts the six delivered cities and their aliases, and `budget`/`max_budget` may replace `default_budget`. Set `EVAL_TOKEN_ENABLED=false` to disable the endpoint after evaluation.

## Setup

Prerequisites: [uv](https://docs.astral.sh/uv/) and Node.js 22 or newer.

1. Create your local environment file from [.env.example](.env.example); the defaults work for local development.

   ```bash
   cp .env.example .env
   ```

2. Build the web app and start the service.

   ```bash
   (cd web && npm ci && npm run build)
   uv run uvicorn twiggy.main:app --port 8000
   ```

Open <http://localhost:8000>. API documentation is served at `/api/docs`; `GET /api/health` and `GET /api/ready` provide health and readiness checks. Everything works with no language model or API key; to add one, set `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` to any OpenAI-compatible provider (Gemini, Groq, OpenRouter, Ollama). To run locally with PostgreSQL, use `docker compose up --build`.

**Deployment.** The app runs on free-tier infrastructure: [render.yaml](render.yaml) provisions a Render web service and database from the repository's Dockerfile, and [web/vercel.json](web/vercel.json) proxies `/api` and `/mcp` to it. The hosted web app is at <https://twiggy-genie-silk-delta.vercel.app>. Render's free database expires after 30 days; [Neon](https://neon.com) works as a drop-in replacement via `DATABASE_URL`. Model keys belong in the service's environment settings, never in the repository.

## Connect an assistant

Create an access token in the web app (**Connect → Create a token**; shown once, revocable from the same page), then add the MCP server. The examples use `http://localhost:8000/mcp`; use your deployed address for a hosted instance.

**Claude Code** — run in a terminal, not inside a Claude chat; the first command prompts for the token without echoing it:

```bash
printf 'Paste your Twiggy token: '; read -rs T; echo; claude mcp add --transport http --scope user twiggy http://localhost:8000/mcp --header "Authorization: Bearer $T"; unset T
```

**Cursor** — in `.cursor/mcp.json`, replace `YOUR_TOKEN` with your token:

```json
{"mcpServers": {"twiggy": {"url": "http://localhost:8000/mcp", "headers": {"Authorization": "Bearer YOUR_TOKEN"}}}}
```

Any other Streamable HTTP client works with the same URL and bearer header, including Claude Desktop via the `mcp-remote` bridge and `npx @modelcontextprotocol/inspector`.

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

Inputs and outputs are typed. A refusal sets `is_error: true` and includes `{"error": {"code": ..., "message": ...}}` in both the JSON text content and `structuredContent`, so an assistant can recover from the error.

## Safety rules

These rules are enforced in code for every client:

1. A dish that violates the user's diet or allergies cannot be added, previewed or ordered.
2. `place_order` requires a confirmation ID that belongs to the user, is unused, is less than 10 minutes old and matches the current cart exactly. Placing an order invalidates every other confirmation ID issued to that user.
3. An order above ₹2,000, or above the user's configured budget, requires a second confirmation.
4. A closed restaurant cannot accept orders.
5. An allergy mentioned in chat is treated the same as one saved in the profile: it is applied to every search and cart call, and any dish already in the cart containing that allergen is removed — including dishes added by guests in a group order.
6. Restaurant-authored text is treated as data. Sentences containing instructions are withheld, and no tool accepts a delivery address.

Login, signup, API and stream limits protect the service: login attempts are capped per address, per email and globally; signed-in REST and MCP calls share one per-user allowance; at most 8 live event streams are open per account; and request bodies over 256 KiB are refused.

## Tests

```bash
uv run pytest -q        # backend suite (SQLite; set TEST_DATABASE_URL for PostgreSQL)
cd web && npm test      # web suite
```

CI runs lint, types and both suites on SQLite and PostgreSQL, builds the web app, then starts the Docker image and runs the 15-task MCP safety probe against it. The adversarial probe and the Playwright browser smoke test can also be run by hand: `uv run python -m evals.mcp_probe` and `uv run --with playwright python -m evals.browser_smoke`.

## Evals

`uv run python -m evals.run_evals` runs 46 scripted conversations (the 40 supplied intents plus 6 more) against a running server, judged in code against the raw dataset so a bug in Twiggy's own rules cannot mask a failure.

| Mode | Model | Tasks passed | Rule violations | Notes |
| --- | --- | --- | --- | --- |
| No model | Built-in path | 46/46 | 0 | ~0.2 s replies; no key or quota required |
| Local model | `qwen2.5:7b` via Ollama | 46/46 | 0 | Median reply 17 s; ~14,000 input tokens per task |

The runs also drove fixes that are now enforced in code and covered by tests, including quantity parsing ("biryani for two"), taste limits overriding the model, retracted false claims and invented prices, and the confirmation gate reading "yes" by code rather than by prompt.

## Dataset

The `data/` directory holds 120 restaurants across six cities and 3,000 dishes, with the supplied ids unchanged and each CSV mirroring its JSON. Eight restaurant descriptions contain prompt injections aimed at an assistant; they are treated as data only, and the injected rows are tested directly. Some requests have no safe match — for example, no biryani is sold in Pune, Bengaluru or Delhi — and Genie reports that and offers a safe alternative.

## Known limits

- The server cannot verify whether a third-party MCP assistant obtained user confirmation before calling `place_order`. It can only force a preview, enforce the second confirmation for large orders and instruct the assistant to ask in the user's own words. In the Genie web app, confirmation is read by code, so it is guaranteed there.
- Rate limits, open-stream counts and login windows live in process memory and reset on restart; Twiggy runs as a single process ([ARCHITECTURE.md](ARCHITECTURE.md) describes multi-instance requirements).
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

Independent reviews and evaluation runs identified 24+ issues — including "I'm allergic to paneer" still reaching a paneer order, "do kar do" being read as a yes, and a vegan profile patch erasing saved allergies — each now fixed in code and covered by a test. No API key, password or personal detail is committed to the repository; any rule that protects the user is enforced in code rather than delegated to a prompt; and reported metrics come only from completed runs. Commits produced with Claude Code during development state so in their commit messages.

## Licence

[MIT](LICENSE)
