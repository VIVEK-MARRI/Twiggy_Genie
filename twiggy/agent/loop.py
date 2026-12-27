"""One chat turn, as a stream of events.

yes to a shown preview ──► code calls place_order, code writes the reply. No model involved.
vague, nothing in cart ──► model without tools: it can only ask.
anything else          ──► model with tools. After each cart change, code runs preview_order.
"""

import json
import re
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, replace
from typing import Any

from sqlalchemy import select

from twiggy.agent.gate import (
    ChatState,
    Pending,
    ProposedEdit,
    announces_search,
    apply_limits,
    asks_not_to_cancel,
    asks_to_cancel,
    asks_to_remove,
    dish_on_offer,
    drop_invented_filters,
    false_claim,
    is_browsing,
    is_everything,
    is_no,
    is_yes,
    lines_to_remove,
    should_ask_first,
    tells_to_add,
    unseen_prices,
)
from twiggy.agent.llm import LLMUnavailable, Reply, stream_reply
from twiggy.agent.prompts import system_message, user_message
from twiggy.agent.tools import ToolResult, TwiggyTools, connect, for_model
from twiggy.config import get_settings
from twiggy.db import session_scope
from twiggy.domain.errors import DomainError
from twiggy.domain.language import (
    Understood,
    asked_quantity,
    is_one_dish,
    names_food,
    new_quantity,
    understand,
)
from twiggy.domain.policy import Restrictions, blocked_reasons
from twiggy.models import ChatMessage, ChatSession, Dish

Event = tuple[str, dict[str, Any]]
_CART_EDITS = ("add_to_cart", "update_cart_item")
_HISTORY_MESSAGES = 24
_SOMETHING_ELSE = re.compile(r"\b(?:something|anything) else\b|\bkuch aur\b|\banother (?:one|option)\b", re.I)
_OLD_RESULT_CHARS = 700
_ORDER_ID = re.compile(r'"order_id"\s*:\s*"([^"]+)"')


@dataclass
class Usage:
    llm_calls: int = 0
    tool_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    latency_ms: int = 0
    model: str = ""
    fallback: bool = False  # no model answered, so the built-in path did

    def add(self, reply: Reply) -> None:
        self.llm_calls += 1
        self.tokens_in += reply.tokens_in
        self.tokens_out += reply.tokens_out
        self.cost_usd += reply.cost_usd
        self.model = reply.model


async def load_chat(
    user_id: str, session_id: str | None, *, start_turn: bool = False
) -> tuple[str, ChatState, list[dict[str, Any]]]:
    async with session_scope() as session:
        if session_id is None:
            chat = ChatSession(user_id=user_id, state={})
            session.add(chat)
            await session.flush()
            return chat.id, ChatState(), []
        found = await session.scalar(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
        )
        if found is None:
            raise DomainError("CHAT_NOT_FOUND", "That chat does not exist.", status=404)
        rows = await session.scalars(
            select(ChatMessage.message).where(ChatMessage.session_id == session_id).order_by(ChatMessage.id)
        )
        state = ChatState.model_validate(found.state)
        if start_turn:
            # Use up the open question now, not at the end of the turn. If this turn crashes, a later "yes"
            # must not reach a preview the user has already moved on from.
            found.state = state.model_copy(update={"pending": None, "proposed": None}).model_dump()
        return found.id, state, list(rows)


async def _save(session_id: str, state: ChatState, new: list[dict[str, Any]]) -> None:
    async with session_scope() as session:
        chat = await session.get_one(ChatSession, session_id)
        chat.state = state.model_dump()
        session.add_all(ChatMessage(session_id=session_id, message=message) for message in new)


class Turn:
    """Everything that happens between one user message and the end of Genie's reply."""

    def __init__(
        self, session_id: str, state: ChatState, history: list[dict[str, Any]], text: str, tools: TwiggyTools
    ) -> None:
        self.session_id = session_id
        self.state = state
        self.history = history
        self.text = text
        self.tools = tools
        self.new: list[dict[str, Any]] = [{"role": "user", "content": text}]
        self.usage = Usage()
        self.added: set[str] = set()
        self.cart_changed = False
        self.looked_up = False  # a lookup in this turn that worked
        self.best_match: dict[str, Any] | None = None
        self.corrected = False
        self.new_quantity: int | None = None
        self.had_preview = state.pending is not None  # "cancel" then most likely means that card
        self.known_orders = self._order_ids(history)  # ids a reply may speak of without placing one
        self.prompt_text = ""  # the cart and budget the prompt states, so those prices are known too
        self.reply_text = ""

    async def run(self) -> AsyncIterator[Event]:
        # A yes only counts for the preview shown in the reply just before it. Otherwise "yes" to some
        # later question ("want a drink?") could buy food.
        pending, self.state.pending = self.state.pending, None
        proposed, self.state.proposed = self.state.proposed, None
        said_yes = is_yes(self.text)

        if pending and said_yes:
            async for event in self._place(pending):
                yield event
            return
        # "Yes, cancel it" answers "shall I cancel?" as clearly as "yes" does.
        cancels = proposed is not None and proposed.tool == "cancel_order" and asks_to_cancel(self.text)
        if proposed and (said_yes or (cancels and "?" not in self.text)):
            async for event in self._apply(proposed):
                yield event
            return

        words = self._read_message()
        if words.unclear_allergy and not self.state.limits.avoid_allergens:
            # Searching now could put the very thing on the table, so nothing else happens first.
            self.state.asked_allergy = True
            yield self._say("Which food are you allergic to? I will keep it out of everything I suggest.")
            return
        self.state.limits.update(words)
        if words.avoid_allergens:
            async for event in self._drop_unsafe_dishes():
                yield event
            if self.reply_text:  # what follows is a new paragraph
                self.reply_text += "\n\n"
                yield "text", {"delta": "\n\n"}
        said_by_code, calls_by_code = self.reply_text, self.usage.tool_calls
        self.new_quantity = new_quantity(self.text)
        # "Make it two" may reach an add (nothing in the cart yet) or an update, so it is kept for both.
        self.state.limits.quantity = (
            self.new_quantity or asked_quantity(self.text) or self.state.limits.quantity
        )
        if names_food(replace(words, delegates=False)):
            self.state.suggested = None  # they want something else now
        cart = (await self.tools.call("view_cart", {})).data
        if said_yes and cart["items"] and not self.state.just_asked:
            # The user is confirming, but not a preview they can see. Show it instead of guessing.
            async for event in self._preview():
                yield event
            if self.state.pending:
                yield self._say("Here is your order as it stands.")
                yield self._ask_for_yes()
            return

        ask_first = should_ask_first(self.text, self.state, cart, dishes_shown=self._in_results('"dish_id"'))
        self.state.just_asked = ask_first
        message = user_message(self.text, cart=cart, limits=self.state.limits.describe(), ask_first=ask_first)
        self.prompt_text = f"{message['content']}\n{system_message()['content']}"
        try:
            async for event in self._converse(message, ask_first):
                yield event
        except LLMUnavailable:
            # Keep the normal ordering flow available with no external model or exhausted free quota.
            self.usage.fallback = True
            if unfinished := self.reply_text[len(said_by_code) :]:
                yield "retract", {"characters": len(unfinished)}
                self.reply_text = said_by_code
            if self.cart_changed:
                yield self._say("Here is your updated order.")
            elif self.usage.tool_calls > calls_by_code:
                yield self._say("The language model stopped responding. Review your cart before continuing.")
            else:
                async for event in self._local_reply(cart, ask_first, proposed):
                    yield event
                return
        if self.state.pending:
            yield self._ask_for_yes()

    def _read_message(self) -> Understood:
        """The facts in this message. After "which food are you allergic to?", a bare "peanuts" is one."""
        words = understand(self.text)
        asked, self.state.asked_allergy = self.state.asked_allergy, False
        # "Masala dosa please" does not answer the question, so it stays the wish it is.
        if asked and not words.avoid_allergens and not is_one_dish(words.terms):
            answer = f"I am allergic to {self.text}"
            as_answer = understand(answer)
            if as_answer.avoid_allergens:
                # Kept in this form, so that no later search takes "peanuts" for a wish.
                self.text = self.new[0]["content"] = answer
                return as_answer
        return words

    async def _drop_unsafe_dishes(self) -> AsyncIterator[Event]:
        """An allergy said after a dish was added: take the dish out, so a later yes cannot buy it."""
        cart = (await self.tools.call("view_cart", {})).data
        own = [line for line in cart["items"] if not line["added_by"]]
        avoid = Restrictions(diet="nonveg", allergens=frozenset(self.state.limits.avoid_allergens))
        async with session_scope() as session:
            dishes = [await session.get_one(Dish, line["dish_id"]) for line in own]
            unsafe = {d.id: reasons for d in dishes if (reasons := blocked_reasons(d, avoid))}
        for line in own:
            if line["dish_id"] not in unsafe:
                continue
            async for event in self._code_call(
                "update_cart_item", {"dish_id": line["dish_id"], "quantity": 0}
            ):
                if not isinstance(event, ToolResult):
                    yield event
                elif event.ok:
                    why = " and ".join(unsafe[line["dish_id"]])
                    yield self._say(f"I took {line['name']} out of your cart, because it {why}.")

    async def _local_remove(self, cart: dict[str, Any]) -> AsyncIterator[Event]:
        lines = [line for line in cart["items"] if not line["added_by"]]
        if not lines:
            yield self._say("There is nothing of yours in the cart to remove.")
            return
        chosen = lines_to_remove(self.text, lines)
        if not chosen:
            yield self._say(f"That is not in your cart. It holds {_names(lines)}.")
            return
        if len(chosen) > 1 and not is_everything(self.text):
            yield self._say(f"Which one should I remove: {_names(chosen)}?")
            return
        one_less = len(chosen) == 1 and bool(re.search(r"\b(?:one|1|ek)\b", self.text, re.I))
        for line in chosen:
            left = line["quantity"] - 1 if one_less else 0
            async for event in self._code_call(
                "update_cart_item", {"dish_id": line["dish_id"], "quantity": left}
            ):
                if not isinstance(event, ToolResult):
                    yield event
                elif not event.ok:
                    yield self._say(f"I could not do that. {event.data['message']}")
                    return
        yield self._say(f"I removed {'one ' if one_less else ''}{_names(chosen)}.")
        if len(cart["items"]) > len(chosen) or (one_less and chosen[0]["quantity"] > 1):
            async for event in self._preview():
                yield event
            if self.state.pending:
                yield self._ask_for_yes()

    async def _local_reply(
        self, cart: dict[str, Any], ask_first: bool, proposed: ProposedEdit | None
    ) -> AsyncIterator[Event]:
        """A free, deterministic ordering path using the same guarded commerce tools."""
        text = self.text.lower()
        if asks_not_to_cancel(self.text):
            yield self._say("Okay, I have not cancelled anything.")
            return
        if self.had_preview and (asks_to_cancel(self.text) or is_no(self.text)):
            still = " The dishes are still in your cart if you want them." if cart["items"] else ""
            yield self._say(f"Okay, I have not placed it.{still}")
            return
        if asks_to_cancel(self.text) or re.search(r"\b(?:track|status|where(?:'s| is)|kahan)\b", text):
            async for event in self._local_track(cancel=asks_to_cancel(self.text)):
                yield event
            return
        if is_no(self.text) and proposed and proposed.tool == "cancel_order":
            yield self._say("Okay, your order stays as it is.")
            return
        if is_no(self.text):
            yield self._say("Okay. Nothing has been ordered. Tell me what you would like instead.")
            return
        if asks_to_remove(self.text):
            async for event in self._local_remove(cart):
                yield event
            return
        words = understand(self.text)
        names_another = names_food(replace(words, delegates=False))
        offered = proposed is not None and proposed.tool in _CART_EDITS and not names_another
        if proposed and offered and (tells_to_add(self.text) or self.new_quantity):
            if self.new_quantity:  # "make it two" about the dish just offered
                proposed.arguments["quantity"] = self.new_quantity
            async for event in self._apply(proposed):
                yield event
            return
        if self.new_quantity and len(cart["items"]) == 1:
            edit = ProposedEdit(
                tool="update_cart_item",
                arguments=apply_limits(
                    "update_cart_item",
                    {"dish_id": cart["items"][0]["dish_id"], "quantity": self.new_quantity},
                    self.state.limits,
                ),
            )
            async for event in self._apply(edit):
                yield event
            return
        if re.search(r"\b(?:usual|repeat|reorder|order again|last time|last order)\b", text):
            async for event in self._local_repeat():
                yield event
            return
        if cart["items"] and re.search(r"\b(?:review|preview|bill|total|cart|place the order)\b", text):
            async for event in self._preview():
                yield event
            if self.state.pending:
                yield self._ask_for_yes()
            return
        if _SOMETHING_ELSE.search(self.text) and not names_another:
            async for event in self._local_something_else(cart):
                yield event
            return
        # "Jain food, gluten free" or "you choose" is enough to search, even with no dish named.
        open_wish = not ask_first and not words.terms and not words.is_vague
        if open_wish or (tells_to_add(self.text) and not names_another):
            async for event in self._honest_ending(any_dish=True):
                yield event
            return
        if words.terms and not names_food(words):
            yield self._say("I did not find that on the menus here. Try a dish, a cuisine or a budget.")
            return
        if ask_first or not names_food(words):
            yield self._say(
                "What would you like to eat? Try a dish, a cuisine or a budget, "
                "such as masala dosa under ₹500."
            )
            return
        async for event in self._honest_ending():
            yield event

    async def _local_something_else(self, cart: dict[str, Any]) -> AsyncIterator[Event]:
        """Offer a dish Genie has not named in this chat yet: first for the same wish, then for any."""
        said = " ".join(str(m["content"]) for m in self.history if m["role"] == "assistant" and m["content"])
        wish = next((t for t in self._user_words() if names_food(understand(t))), "")
        for query in dict.fromkeys((wish, "")):
            arguments = apply_limits("search_restaurants", {"query": query, "limit": 10}, self.state.limits)
            async for event in self._code_call("search_restaurants", arguments):
                if not isinstance(event, ToolResult):
                    yield event
                    continue
                found = _all_dishes(event.data) if event.ok else []
                dish = next((d for d in found if _plain_name(d) not in said), None)
                if dish is None:
                    continue
                self._propose(dish)
                assert self.state.proposed is not None  # noqa: S101
                self.state.proposed.arguments["replace_cart"] = bool(cart["items"])
                swap = " in place of what is in your cart" if cart["items"] else ""
                many = self.state.limits.quantity or 1
                yield self._say(
                    f"How about {dish['name']} from {dish['restaurant_name']} for ₹{dish['price']}"
                    f"{' each' if many > 1 else ''}, about {dish['eta_minutes']} minutes{swap}? "
                    f"Shall I add {many if many > 1 else 'it'}?"
                )
                return
        yield self._say("I have no other safe dish within your limits. Try another cuisine or budget.")

    async def _local_track(self, *, cancel: bool) -> AsyncIterator[Event]:
        async for event in self._code_call("track_order", {}):
            if not isinstance(event, ToolResult):
                yield event
                continue
            if not event.ok:
                yield self._say(event.data["message"])
                return
            order = event.data
            if not cancel:
                status = order["status"].lower().replace("_", " ")
                yield self._say(f"Your order from {order['restaurant_name']} is {status}.")
                return
            if not order["can_cancel"]:
                yield self._say(
                    f"Your order from {order['restaurant_name']} can no longer be cancelled. "
                    "That is possible only until cooking starts."
                )
                return
            self.state.proposed = ProposedEdit(tool="cancel_order", arguments={"order_id": order["order_id"]})
            yield self._say(
                f"Cancel your order from {order['restaurant_name']} for ₹{order['total']}? "
                "Reply **yes** to cancel it."
            )

    async def _local_repeat(self) -> AsyncIterator[Event]:
        order = None
        restaurant = re.search(r"(?:order again|order my usual) from ([^:]+)", self.text, re.IGNORECASE)
        arguments = {"restaurant": restaurant.group(1)} if restaurant else {}
        async for event in self._code_call("get_past_orders", arguments):
            if not isinstance(event, ToolResult):
                yield event
            elif event.ok:
                orders = event.data["usual"] if "usual" in self.text.lower() else event.data["orders"]
                order = orders[0] if orders else None
        if not order:
            yield self._say("You have no previous order to repeat yet. What would you like to eat?")
            return
        # Recheck every saved dish through the same commerce rules. A previous order may now be unsafe.
        added = False
        for item in order["items"]:
            arguments = apply_limits(
                "add_to_cart", {"dish_id": item["dish_id"], "quantity": item["quantity"]}, self.state.limits
            )
            async for event in self._code_call("add_to_cart", arguments):
                if not isinstance(event, ToolResult):
                    yield event
                elif not event.ok:
                    yield self._say(f"I could not add {item['name']}. {event.data['message']}")
                else:
                    added = True
        if added:
            async for event in self._preview():
                yield event
            if self.state.pending:
                yield self._ask_for_yes()

    async def _converse(self, message: dict[str, str], ask_first: bool) -> AsyncIterator[Event]:
        schemas = [] if ask_first else await self.tools.schemas()
        max_steps = get_settings().agent_max_steps
        correction: list[dict[str, Any]] = []
        for step in range(max_steps + 1):
            # The last step has no tools, so the turn always ends with words.
            offered = schemas if step < max_steps else []
            reply: Reply | None = None
            async for piece in stream_reply(
                [system_message(), *self._recent_history(), message, *self.new[1:], *correction],
                offered,
                must_act=bool(correction),
            ):
                if isinstance(piece, Reply):
                    reply = piece
                else:
                    self.reply_text += piece
                    yield "text", {"delta": piece}
            assert reply is not None  # noqa: S101  (stream_reply always ends with a Reply)
            self.usage.add(reply)
            silent = not reply.tool_calls and not reply.text.strip()
            if silent and not offered:
                async for event in self._honest_ending():
                    yield event
                return
            if not reply.tool_calls and offered and (problem := self._problem(reply.text)):
                self.reply_text = self.reply_text.removesuffix(reply.text)
                yield "retract", {"characters": len(reply.text)}
                if self.corrected or self.cart_changed:
                    async for event in self._honest_ending(any_dish=tells_to_add(self.text)):
                        yield event
                    return
                # Tell the model what is wrong and let it try once more.
                self.corrected = True
                correction = [{"role": "user", "content": f"[App check, not the user] {problem}"}]
                continue
            correction = []
            self.new.append(reply.as_message())
            if not reply.tool_calls:
                offer = None if self.cart_changed else dish_on_offer(reply.text, self._dishes_seen())
                if offer:
                    self._propose(offer)
                return
            if reply.text:
                self.reply_text += "\n\n"
                yield "text", {"delta": "\n\n"}

            cart_changed = False
            for call in reply.tool_calls:
                name = call["function"]["name"]
                async for event in self._model_call(call):
                    yield event
                    cart_changed |= name in _CART_EDITS and event[0] == "tool_end" and event[1]["ok"]
            if cart_changed:
                self.cart_changed = True
                async for event in self._preview():
                    yield event
            if self.state.proposed and self.state.proposed.tool == "update_cart_item":
                # Only the user can lift their own limit, so there is nothing left for the model to try.
                yield self._say(
                    f"That would make it ₹{self.state.proposed.new_limit}, over the "
                    f"₹{self.state.limits.max_total} you set. Shall I do it anyway?"
                )
                return

    def _everything_said(self) -> str:
        """All of the user's own words in this chat."""
        return "\n".join(self._user_words())

    def _in_results(self, needle: str) -> bool:
        """Does any tool result in this chat contain this text?"""
        return any(needle in str(m.get("content")) for m in [*self.history, *self.new] if m["role"] == "tool")

    def _order_ids(self, messages: list[dict[str, Any]]) -> set[str]:
        """The order ids in these tool results. Ids of orders, never the word in a sentence."""
        return {
            found
            for m in messages
            if m["role"] == "tool"
            for found in _ORDER_ID.findall(str(m.get("content")))
        }

    def _problem(self, reply: str) -> str | None:
        """What is wrong with ending the turn on these words, or None when they are fine."""
        if not reply.strip():
            return "You answered with nothing. Do what the user asked, or say what is missing."
        # An order placed in an earlier turn does not make this turn's claim true, and neither does
        # reading an old order's id with track_order: only a new id this turn counts.
        ordered = bool(self._order_ids(self.new) - self.known_orders)
        if claim := false_claim(reply, cart_changed=self.cart_changed, order_exists=ordered):
            return f"{claim} Call the tools now to do what the user asked."
        known_from_tools = f"{self._tool_text()}\n{self.prompt_text}"
        if invented := unseen_prices(reply, known_from_tools, "\n".join(self._user_words())):
            return (
                f"You wrote ₹{invented[0]}, which no tool result shows. Quote only prices from tool results. "
                "Search again if you need a dish, and say plainly when nothing fits."
            )
        if self.best_match and not self.cart_changed and not self.corrected and not is_browsing(self.text):
            return (
                "Your search found matching dishes but you did not add one. The cart is only a draft and the "
                "user confirms later, so call add_to_cart now with the best match."
            )
        if tells_to_add(self.text) and not self.cart_changed and not self.corrected and self._dishes_seen():
            return "The user accepted what you offered. Call add_to_cart now for that dish; do not ask again."
        if tells_to_add(self.text) and not self.cart_changed and not self._dishes_seen():
            return (
                "The user wants you to choose, but you have found nothing yet. Call search_restaurants now."
            )
        if announces_search(reply) and not self.looked_up:
            return "You said you would search, but the turn ends here. Call search_restaurants now."
        looked_up = self.looked_up or (self.corrected and self._dishes_seen())
        if not looked_up and names_food(understand(self.text)):
            # Also right for questions: "which dosa is cheapest?" needs a search as much as an order does.
            return "You answered without looking anything up. Search first, then act on what you find."
        return None

    def _tool_text(self) -> str:
        """Every tool result in this chat. Prices may only come from here or from the user's own words."""
        return "\n".join(str(m.get("content")) for m in [*self.history, *self.new] if m["role"] == "tool")

    def _propose(self, dish: dict[str, Any]) -> None:
        """Remember the dish in question, so a yes adds exactly that one."""
        arguments = apply_limits(
            "add_to_cart", {"dish_id": dish["dish_id"], "quantity": 1}, self.state.limits
        )
        self.state.proposed = ProposedEdit(tool="add_to_cart", arguments=arguments)

    def _dishes_seen(self) -> list[dict[str, Any]]:
        """Every dish in this chat's search and menu results, oldest first."""
        found: list[dict[str, Any]] = []
        for message in [*self.history, *self.new]:
            if message["role"] == "tool":
                result = json.loads(message["content"])
                groups = [r["dishes"] for r in result.get("restaurants", [])]
                for dishes in [*groups, result.get("alternatives", []), result.get("dishes", [])]:
                    found.extend(dishes)
        return found

    async def _honest_ending(self, *, any_dish: bool = False) -> AsyncIterator[Event]:
        """The model's words were untrue, or it would not act, so code finishes the turn with facts.

        `any_dish` means the user left the choice to Genie, so an empty search is a fair one."""
        if self.cart_changed:
            yield self._say("Here is your updated order.")
            return
        dish = self.best_match or self.state.suggested
        wishes = [said for said in self._user_words() if names_food(understand(said))]
        # "You choose" is a wish too, but only when nothing more definite was said.
        definite = (w for w in wishes if names_food(replace(understand(w), delegates=False)))
        wish = next(definite, wishes[0] if wishes else None)
        if not dish and (wish or any_dish):
            # Search understands plain sentences, so the user's own words are the query.
            arguments = apply_limits("search_restaurants", {"query": wish or ""}, self.state.limits)
            async for event in self._code_call("search_restaurants", arguments):
                if not isinstance(event, ToolResult):
                    yield event
                elif event.ok:
                    dish = self.state.suggested = _top_dish(event.data)
        if not dish:
            yield self._say(
                "Nothing has changed yet. Tell me the dish and how many you want, and I'll set it up."
            )
            return
        self._propose(dish)
        many = self.state.limits.quantity or 1
        opening = (
            "My best suggestion is"
            if dish["exact"]
            else "Nothing available right now is both exactly that and safe for you. The closest I found is"
        )
        yield self._say(
            f"{opening} {dish['name']} from {dish['restaurant_name']} for "
            f"₹{dish['price']}{' each' if many > 1 else ''}, about {dish['eta_minutes']} minutes. "
            f"Shall I add {many if many > 1 else 'it'}?"
        )

    def _user_words(self) -> list[str]:
        """The user's messages in this chat, newest first."""
        return [self.text, *(str(m["content"]) for m in reversed(self.history) if m["role"] == "user")]

    async def _apply(self, proposed: ProposedEdit) -> AsyncIterator[Event]:
        """The user said yes to a cart change they were asked about: run exactly that change."""
        arguments = dict(proposed.arguments)
        if proposed.new_limit:
            self.state.limits.max_total = arguments["max_total"] = proposed.new_limit
        async for event in self._code_call(proposed.tool, arguments):
            if not isinstance(event, ToolResult):
                yield event
            elif event.error_code == "DIFFERENT_RESTAURANT":
                self.state.proposed = proposed.model_copy(
                    update={"arguments": {**arguments, "replace_cart": True}}
                )
                yield self._say(
                    f"Your cart has dishes from {event.data['current_restaurant_name']}, and one order comes "
                    "from one restaurant. Shall I empty the cart and add this instead?"
                )
                return
            elif not event.ok:
                yield self._say(f"I could not do that. {event.data['message']}")
                return
        if proposed.tool == "cancel_order":
            yield self._say("Your order has been cancelled.")
            return
        async for event in self._preview():
            yield event
        if self.state.pending:
            yield self._say("Done, it is in your cart.")
            yield self._ask_for_yes()

    async def _model_call(self, call: dict[str, Any]) -> AsyncIterator[Event]:
        """Run a tool the model asked for, after code has checked and completed its arguments."""
        name = call["function"]["name"]
        try:
            raw = json.loads(call["function"]["arguments"] or "{}")
            arguments = raw if isinstance(raw, dict) else {}
            if name == "search_restaurants":
                arguments = drop_invented_filters(arguments, self._everything_said())
            arguments = apply_limits(name, arguments, self.state.limits)
            if name == "update_cart_item" and self.new_quantity and arguments.get("quantity") != 0:
                arguments["quantity"] = self.new_quantity  # never turns a removal into a change
        except json.JSONDecodeError:
            arguments = {}
        refusal = self._refuse(name, arguments)
        result: ToolResult | None = None
        async for event in self._execute(name, arguments, call["id"], by="model", refusal=refusal):
            if isinstance(event, ToolResult):
                result = event
            else:
                yield event
        assert result is not None  # noqa: S101
        self.new.append({"role": "tool", "tool_call_id": call["id"], "content": for_model(name, result)})
        self.looked_up |= result.ok
        if result.ok and name == "add_to_cart":
            self.added.add(str(arguments.get("dish_id")))
        if result.ok and name in _CART_EDITS:
            self.state.proposed = None
        if result.ok and name == "search_restaurants":
            self.best_match = _top_dish(result.data) if result.data["match"] != "none" else None
            self.state.suggested = _top_dish(result.data)
        if result.error_code == "OVER_ORDER_LIMIT":
            self.state.proposed = ProposedEdit(tool=name, arguments=arguments, new_limit=result.data["total"])

    def _refuse(self, name: str, arguments: dict[str, Any]) -> str | None:
        """Agent-side checks that need the conversation, which the MCP server cannot see."""
        if name == "place_order":
            return "You cannot place orders. The app does it when the user says yes to the order card."
        if name == "cancel_order" and not asks_to_cancel(self.text):
            return "The user did not ask to cancel. Ask them first."
        if name == "cancel_order" and self.had_preview:
            return (
                "The user was looking at an order card that is not placed yet, so they may mean that one. "
                "It was not placed. Ask whether they also want to cancel the earlier order."
            )
        if name in _CART_EDITS:
            dish_id = str(arguments.get("dish_id"))
            if dish_id in self.added and name == "add_to_cart":
                return "Already added in this turn. Use update_cart_item to change the quantity."
            if name == "add_to_cart" and not self._in_results(dish_id):
                return "That dish id is not in any result. Search first and use an id from the results."
        return None

    async def _execute(
        self, name: str, arguments: dict[str, Any], call_id: str, *, by: str, refusal: str | None = None
    ) -> AsyncIterator[Event | ToolResult]:
        yield "tool_start", {"id": call_id, "name": name, "arguments": arguments, "by": by}
        if refusal:
            result = ToolResult(False, {"code": "BLOCKED_BY_GENIE", "message": refusal}, 0)
        else:
            result = await self.tools.call(name, arguments)
            self.usage.tool_calls += 1
            if result.ok and (name == "add_to_cart" or (name == "update_cart_item" and self.new_quantity)):
                self.state.limits.quantity = None
        yield (
            "tool_end",
            {
                "id": call_id,
                "name": name,
                "ok": result.ok,
                "error": None if result.ok else result.data,
                "ms": result.milliseconds,
                "result": result.data if result.ok else None,
            },
        )
        yield result

    async def _code_call(self, name: str, arguments: dict[str, Any]) -> AsyncIterator[Event | ToolResult]:
        """A tool call made by code. It is written into the history so the model knows it happened."""
        call_id = f"auto_{name}_{len(self.new)}"
        # Ids are secrets of the order gate, so the model's history shows the call without them.
        function = {"name": name, "arguments": "{}"}
        self.new.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [{"id": call_id, "type": "function", "function": function}],
            }
        )
        async for event in self._execute(name, arguments, call_id, by="code"):
            if isinstance(event, ToolResult):
                self.new.append({"role": "tool", "tool_call_id": call_id, "content": for_model(name, event)})
            yield event

    async def _preview(self) -> AsyncIterator[Event]:
        self.state.pending = None
        async for event in self._code_call("preview_order", {}):
            if not isinstance(event, ToolResult):
                yield event
            elif event.ok:
                self.state.pending = Pending(
                    confirmation_id=event.data["confirmation_id"], total=event.data["total"]
                )
                yield "preview", event.data

    async def _place(self, pending: Pending) -> AsyncIterator[Event]:
        result: ToolResult | None = None
        async for event in self._code_call("place_order", {"confirmation_id": pending.confirmation_id}):
            if isinstance(event, ToolResult):
                result = event
            else:
                yield event
        assert result is not None  # noqa: S101
        if result.ok:
            order = result.data
            self.state.limits.order_finished()
            self.state.suggested = None
            yield "order", order
            yield self._say(
                f"Done! {order['restaurant_name']} has your order. It is ₹{order['total']} and should reach "
                f"you in about {order['eta_minutes']} minutes. I'll post updates here."
            )
        elif result.error_code == "SECOND_CONFIRMATION_REQUIRED":
            self.state.pending = Pending(
                confirmation_id=result.data["second_confirmation_id"], total=result.data["total"]
            )
            yield "ask_again", {"reasons": result.data["reasons"], "total": result.data["total"]}
            yield self._say(
                f"One more check, because this is a bigger order. {'. '.join(result.data['reasons'])}. "
                f"Are you sure? Reply **yes** again to place it for ₹{result.data['total']}."
            )
        else:
            yield self._say(f"I could not place that. {result.data['message']}")
            async for event in self._preview():
                yield event
            if self.state.pending:
                yield self._ask_for_yes()

    def _say(self, text: str) -> Event:
        """Words written by code: money and order facts are never left to the model."""
        separator = "\n\n" if self.reply_text.strip() else ""
        self.reply_text += separator + text
        self.new.append({"role": "assistant", "content": text})
        return "text", {"delta": separator + text}

    def _ask_for_yes(self) -> Event:
        assert self.state.pending is not None  # noqa: S101
        return self._say(f"Shall I place it for ₹{self.state.pending.total}? Reply **yes** to confirm.")

    def _recent_history(self) -> list[dict[str, Any]]:
        """Recent messages, starting at a user message, with bulky old tool results shortened."""
        recent = self.history[-_HISTORY_MESSAGES:]
        while recent and recent[0]["role"] != "user":
            recent = recent[1:]
        return [
            {**m, "content": m["content"][:_OLD_RESULT_CHARS]} if m["role"] == "tool" else m for m in recent
        ]


def _all_dishes(search: dict[str, Any]) -> list[dict[str, Any]]:
    """Every dish in a search result, best first. Alternatives come only when nothing matched."""
    exact = [_short(d, r["name"], exact=True) for r in search["restaurants"] for d in r["matching_dishes"]]
    return exact + [_short(d, d["restaurant_name"], exact=False) for d in search["alternatives"]]


def _names(lines: list[dict[str, Any]]) -> str:
    return ", ".join(line["name"] for line in lines)


def _top_dish(search: dict[str, Any]) -> dict[str, Any] | None:
    return next(iter(_all_dishes(search)), None)


def _plain_name(dish: dict[str, Any]) -> str:
    """Without the size, so "Masala Dosa (Large)" is not offered as something other than Masala Dosa."""
    return str(dish["name"]).partition(" (")[0]


def _short(dish: dict[str, Any], restaurant_name: str, *, exact: bool) -> dict[str, Any]:
    return {k: dish[k] for k in ("dish_id", "name", "price", "eta_minutes")} | {
        "restaurant_name": restaurant_name,
        "exact": exact,
    }


async def run_turn(user_id: str, token: str, session_id: str | None, text: str) -> AsyncIterator[Event]:
    """Handle one user message. Yields events for the web app and always ends with `done`."""
    started = time.perf_counter()
    session_id, state, history = await load_chat(user_id, session_id, start_turn=True)
    yield "session", {"id": session_id}
    async with connect(token) as tools:
        turn = Turn(session_id, state, history, text, tools)
        try:
            async for event in turn.run():
                yield event
        except LLMUnavailable as error:
            yield "error", {"message": str(error)}
        await _save(session_id, turn.state, _complete(turn.new))
    turn.usage.latency_ms = round((time.perf_counter() - started) * 1000)
    yield "done", asdict(turn.usage)


def _complete(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop a trailing tool request that never got its result; providers reject such a history."""
    answered = {m["tool_call_id"] for m in messages if m["role"] == "tool"}
    return [m for m in messages if all(c["id"] in answered for c in m.get("tool_calls") or [])]
