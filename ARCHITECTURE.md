# Architecture

Twiggy is one Python process on one port. It serves the REST API, the MCP server, the Genie chat and the built web app.

```mermaid
flowchart LR
  browser[Web app] -->|REST, chat stream, live events| api
  clients[Claude Code, Claude Desktop,<br/>Cursor, Inspector, test runner] -->|MCP over HTTP, bearer token| mcp
  subgraph process [One FastAPI process]
    api[REST API] --> genie[Genie agent]
    genie -->|same MCP tools, same token| mcp["/mcp server"]
    api --> service[Service layer]
    mcp --> service
    sim[Order simulator] --> service
    service --> rules[Domain rules]
  end
  genie --> llm[Language model]
  rules --> db[(SQLite or Postgres)]
```

## Where it runs

```mermaid
flowchart LR
  person[Browser] --> vercel[Vercel<br/>web app files]
  vercel -->|"passes on /api and /mcp"| render[Render<br/>the FastAPI process]
  assistant[MCP client] -->|"/mcp"| render
  render --> db[(Render Postgres)]
  render -.->|optional| llm[Language model]
```

| Part | Address |
| --- | --- |
| Web app, on Vercel | https://twiggy-genie-silk-delta.vercel.app |
| API, MCP and a second copy of the web app, on Render | https://twiggy-genie-u8uv.onrender.com |

- **Vercel only serves files.** [web/vercel.json](web/vercel.json) passes `/api` and `/mcp` on to Render, so the browser sees one site and the login cookie needs no cross-site rules. All logic and data are on Render.
- **Assistants connect to Render directly.** `/mcp` also works through Vercel, but that adds a hop for nothing.
- **Same code everywhere.** Render builds the [Dockerfile](Dockerfile) from [render.yaml](render.yaml). On a laptop the same process runs on SQLite with no other service.
- **Two deploys per change.** A push updates Vercel by itself. Render's deploy has had to be started from its dashboard. Until it finishes, a new page can call an API that is not there yet.
- **The model is optional.** Without `LLM_*` settings Genie uses its built-in path, described under "Ask or act".

## The main idea

**The model suggests. Code decides.** A language model picks dishes and writes sentences. Every rule that protects the user is ordinary code that runs whatever the model says:

| Rule | Where | Why there |
| --- | --- | --- |
| Diet and allergies | `domain/policy.py`, checked on add, preview and place | A model can be talked out of a rule. An `if` cannot. |
| No order without a yes | `domain/orders.py` (confirmation id) and `agent/gate.py` | See below. |
| Ask again above ₹2,000 | `domain/orders.py` | Applies to every client, not only Genie. |
| Limits the user states ("under 300") | `domain/language.py`, `agent/gate.py` | Added to every tool call, so the model cannot forget them. |
| Restaurant text is data | `domain/sanitize.py` | Instruction-like sentences never reach any model. |
| The address | Only in the profile | No tool accepts an address, so no text can change it. |

Genie has no shortcut. It is an MCP client of our own server, with the user's own token. Whatever holds for Genie holds for Claude Desktop, and the reverse.

## How an order is placed

```mermaid
sequenceDiagram
  actor User
  participant Genie as Genie (code)
  participant Model
  participant MCP
  User->>Genie: something spicy under 300
  Genie->>Model: message, facts, tools (place_order is not in the list)
  Model->>MCP: search_restaurants, add_to_cart
  Genie->>MCP: preview_order
  MCP-->>Genie: confirmation id, total, address
  Genie-->>User: order card and "Reply yes to confirm"
  User->>Genie: yes
  Genie->>MCP: place_order(confirmation id)
  MCP-->>Genie: order, or a refusal
```

### Why the confirmation id lives in code

If the only guard were a prompt ("always ask first"), one clever sentence or one bad model answer could spend money. So the id is a database row that:

- is created only by `preview_order`, for one user;
- stores a fingerprint of the cart: dishes, amounts, prices and address. Change any of them and the id is dead;
- expires after 10 minutes;
- works once. It is used up by a single `UPDATE ... WHERE used_at IS NULL`, so four parallel calls still place one order;
- is checked again at placement for open restaurant, diet, allergies and limits.

In Genie the model never sees `place_order` or the id. Code calls it, and only when the whole message is a plain yes to the preview in the reply just before. "Yes but make it two" is an edit. The open question is used up when the next message arrives, not when the turn ends, so a crash cannot leave an old preview waiting for a yes.

Above ₹2,000 or above the user's own budget, the first `place_order` returns `SECOND_CONFIRMATION_REQUIRED` with a second id.

**What this cannot do:** the MCP server cannot see whether another assistant really asked its user. It can only force that assistant through a preview, and through a second step for big orders. The server instructions and tool descriptions tell the assistant to ask in the user's own words. In Genie, we control both sides, so there it is guaranteed.

## Ask or act

`should_ask_first` in `agent/gate.py` decides, before the model runs:

- The message names nothing (no dish, cuisine, taste, price, time or preference), the cart is empty and no dishes were shown: the model gets **no tools**, so all it can do is ask one question.
- Otherwise it gets the tools and must act. The cart is only a draft, so a wrong guess costs nothing.
- It never asks two such questions in a row.

**With no model** (none configured, quota used up, or every provider down), `_local_reply` in `agent/loop.py` makes the same decision with fixed rules. A dish, cuisine, diet, limit or "you choose" leads to a search and one named suggestion. Anything vaguer gets one question. It uses the same MCP tools and the same yes, so the safety rules do not change. Cancelling is asked about first and done only after a yes. "Remove the dosa" and "empty my cart" work too, and a dish from a second restaurant leads to the question whether to replace the cart.

**What counts as a yes** (`is_yes` in `agent/gate.py`): the whole message must be made of known yes phrases in English, Hinglish or Hindi. One unknown word, a question, thanks alone or a number means it is not a yes. "do kar do" is the case that shaped this: "kar do" means "do it", but "do" is also the number two. A missed yes costs one more tap; a wrong one spends money.

**Allergies in chat** (`_said_allergies` in `domain/language.py`) are read word by word next to "allergic to" or "allergy". Unknown foods such as mustard are kept: dishes with that word in the name are refused, and the user is told the menus cannot confirm the rest. If an allergy is mentioned but not named, code asks which one and nothing is searched until the user has replied.

`agent/loop.py` also checks the model's last words against what really happened. "I've added it" without a successful cart call is taken back (`retract` event) and the model gets one more try. If it fails again, code writes an honest reply.

Three more facts are fixed by code rather than trusted to the model, each added after an eval failure:

- **How many.** "For two" or "10 of the first one" is parsed (`asked_quantity`) and written into the `add_to_cart` call, and "make it two" into `update_cart_item`, or into `add_to_cart` when the dish was only offered so far. A removal (quantity 0) is never overridden. A 7B model had ordered one plate for "chicken biryani for two".
- **Prices.** A reply may only quote a price found in a tool result or the user's own words (a total may be a known price times 2 to 12). A reply with a price that appears nowhere is taken back like a false claim. A model had offered "Ladoo for ₹100", a dish that did not exist.
- **Taste.** "Less spicy" and "teekha" set a spice range that replaces whatever the model searched for.

## Earlier chats

The sidebar lists a user's chats, latest first, and any of them can be opened and continued, ordering included.

- **What is saved:** every message and tool result, plus a small state: limits, allergies said in that chat, the last suggestion and the open question. The model is sent only the most recent messages; the limits and allergies come from the state, so they still apply in a long chat.
- **The cart belongs to the user, not the chat.** Opening an old chat shows today's cart.
- **An old yes is not a yes.** The confirmation id has the same 10-minute life in every chat. Saying yes in a chat from yesterday brings a fresh preview, and only a yes to that one orders.
- **Privacy:** every read, reply and delete checks the owner. Someone else's chat id gets the same 404 as one that does not exist.
- **Deleting** a chat removes its messages. Carts and orders stay.

`GET /api/chat` lists up to 50, `GET /api/chat/{id}` reads one and `DELETE /api/chat/{id}` removes one.

## The four bonus features

| Feature | How it works |
| --- | --- |
| Voice | The browser's own speech recognition and speech output (`web/src/voice.ts`), so our server never receives audio. The browser may use its maker's online speech service. Browsers without it do not show the button. |
| Hinglish | `domain/language.py` reads limits, quantities and allergies, and `agent/gate.py` reads yes and no, before any model runs. |
| Group orders | A shared link that lasts 3 hours, for up to 20 guests. A dish must be safe for the guest and fit the host's profile. Only the host sees the address and can place the order. |
| Time and weather | Fixed rules in `domain/suggestions.py`, run through the normal safe search. Open-Meteo is asked for the city centre, never the user's location. If it does not answer in 2 seconds, the ideas use the time alone. |

## Data model

```mermaid
erDiagram
  users ||--o{ api_tokens : "logs in with"
  users ||--|| carts : has
  users ||--o{ order_previews : approves
  users ||--o{ orders : places
  users ||--o{ chat_sessions : keeps
  users ||--o{ group_orders : hosts
  restaurants ||--o{ dishes : sells
  restaurants |o--o{ carts : "fills, one at a time"
  restaurants ||--o{ orders : cooks
  carts ||--o{ cart_items : holds
  dishes ||--o{ cart_items : "is in"
  order_previews ||--o| orders : "is used once by"
  orders ||--o{ order_items : lists
  orders ||--o{ order_events : records
  chat_sessions ||--o{ chat_messages : contains
  group_orders ||--o{ group_guests : invites
```


| Table | Holds |
| --- | --- |
| `users`, `api_tokens` | Profile. Passwords as argon2, tokens as SHA-256 hashes. |
| `restaurants`, `dishes` | The dataset, ids unchanged, loaded at start. |
| `carts`, `cart_items` | One open cart per user, from one restaurant, with this order's limits. |
| `order_previews` | The confirmation ids described above. |
| `orders`, `order_items`, `order_events` | Dish names and prices are copied, so later menu changes do not rewrite history. |
| `chat_sessions`, `chat_messages` | The chat and the few facts code remembers between turns. A chat is named after its first message and sorted by its latest, so the list needs no extra columns. |
| `group_orders`, `group_guests` | Shared links. Guests get a token that works only for their own dishes in that group. |

**Delivery time** is the slowest dish's prep time plus travel: straight-line distance × 1.3 for roads, at 24 km/h. Twiggy adds no fees, so the total is the sum of the dishes and a "₹300 limit" means one thing.

**Order status** is moved by a one-second loop in the process, which sleeps when no order is on its way. Due times are computed from the order's own timestamps, so a restart catches up instead of losing orders. By default two real seconds are one simulated minute of cooking or travel.

**Live updates** use server-sent events. Cart and order changes are published to that user's open tabs as they happen: most from `service.py`, and a guest's group-order edit from the groups route with the same event shape. That is why a dish added from Claude Desktop appears in the web app.

## How it is checked

- **On every push** GitHub Actions runs lint, types and the tests on SQLite and on Postgres, builds the web app, then starts the Docker image and runs the 15 MCP safety tasks against it.
- **By hand:** the 46 conversation tasks in `evals/run_evals.py`, with a model and without one, and `evals/browser_smoke.py`, which clicks through the app at desktop and phone size.

Results and commands are in the [README](README.md#tests).

## Trade-offs

- **Free hosting.** Render's free server sleeps after 15 idle minutes, so the next visit waits about a minute, and its free database is deleted after 30 days. `DATABASE_URL` can point to any other Postgres.

- **Browser security.** Every response carries a content policy that allows this site's own scripts, its own and inline styles, and its own and `data:` images and fonts, plus `nosniff` and no framing. The one exception is `/api/docs`, which may also load Swagger from the jsDelivr CDN. Cookies are HttpOnly and SameSite=Lax. Hashed asset files are cached for a year; `index.html` is always revalidated.
- **Public test logins.** The README prints the password of two shared accounts so that anyone can look around. They hold nothing private and are reset at every start. `TEST_LOGINS_ENABLED=false` stops creating them.
- **Open test tokens.** `/api/eval/token` needs no login, as the brief requires. It allows 300 calls a minute per address and 600 new accounts a minute in total. The total exists because a caller can fake the address header.
- **Shared model quota.** Model calls are capped for all users together (`LLM_CALLS_PER_MINUTE`, `LLM_CALLS_PER_DAY`). Beyond the cap, or when every provider fails, Genie answers with its built-in path instead.
- **One change at a time per user.** Cart and order calls take a lock per user, and Postgres also locks the cart row. Assistants send tool calls in parallel, so without it two first calls could collide.
- **Menus are cached for a minute** for search only. Adding, previewing and ordering always read the database, so a stale price can be shown but never charged.
- **One process.** Live updates, rate limits and the simulator are in memory. More than one replica would need Redis or Postgres `LISTEN/NOTIFY` behind `events.py` and a lock around the simulator.
- **Abuse limits.** Sliding-window limits cover login (per address, per email and globally), signup and eval accounts, chat, and signed-in API and MCP calls (one shared per-user `API_RATE_PER_MINUTE`). Keys are bounded and prune expired entries, so forged addresses cannot grow memory without limit. A caller cannot dodge a per-address limit by making up `X-Forwarded-For`, because the container only believes forwarded headers from loopback and private networks. At most 8 live event streams are allowed per account, and request bodies are capped at 256 KiB in middleware. Every 10 minutes expired tokens and ended group links are removed. Limits reset on restart and are per process.
- **Input checks.** Blank names and addresses are trimmed and refused; vegan profiles expand to vegetarian with dairy and egg avoided on every profile route; lone coordinates keep the other half and a city-only change moves to that city's centre. Guest names are restricted to letters, marks, spaces and `.'-` with instruction words denied, because the host's assistant reads them beside a confirmation id. Group cart lines are capped together at 50 portions per dish, and every guest change re-checks the dish, order limit and open restaurant.
- **Bearer tokens instead of OAuth for MCP.** The brief asks for a token per user. Claude Code and Cursor send the token as a header. Claude Desktop needs the `mcp-remote` bridge.
- **Stateless MCP.** Each request carries its token, so restarts do not break clients.
- **Instruction filter by vocabulary.** It removes sentences that talk to an assistant or about orders, addresses and confirmation. New wording could slip through. The filter is therefore only the first layer: even a fooled model has no tool to change an address or skip the confirmation.
- **Fish** is a dataset allergen. Dish names still back up that label and the rest, and we warn the user about any allergy the data cannot confirm.
- **`is_open` is final.** `open_hours` is shown but not used, because the dataset's flag is what the brief tests.
