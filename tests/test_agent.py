"""Genie against a scripted model, so every rule that lives in code is tested without a real one.

The fake model is an OpenAI-compatible HTTP server. Each test queues the replies it should give.
"""

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from conftest import BASE
from sqlalchemy import update

from twiggy.agent import loop
from twiggy.agent.llm import Reply
from twiggy.config import get_settings
from twiggy.db import session_scope
from twiggy.models import OrderPreview, utcnow

Json = dict[str, Any]


class FakeModel:
    """Plays queued replies and records what it was sent."""

    def __init__(self) -> None:
        self.script: list[Any] = []
        self.requests: list[Json] = []

    def say(self, text: str) -> "FakeModel":
        self.script.append(Reply(text=text, model="fake"))
        return self

    def call(self, name: str, **arguments: Any) -> "FakeModel":
        function = {"name": name, "arguments": json.dumps(arguments)}
        call = {"id": f"c{len(self.script)}", "type": "function", "function": function}
        self.script.append(Reply(tool_calls=[call], model="fake"))
        return self

    def crash(self) -> "FakeModel":
        self.script.append(RuntimeError("boom"))
        return self

    async def stream(
        self, messages: list[Json], tools: list[Json], *, must_act: bool = False
    ) -> AsyncIterator[str | Reply]:
        self.requests.append({"messages": messages, "tools": tools, "must_act": must_act})
        reply = self.script.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if reply.text:
            yield reply.text
        yield reply


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeModel:
    fake = FakeModel()
    monkeypatch.setattr(loop, "stream_reply", fake.stream)
    return fake


class Chat:
    def __init__(self, token: str) -> None:
        self.headers = {"Authorization": f"Bearer {token}"}
        self.session_id: str | None = None

    async def send(self, text: str) -> "TurnResult":
        events: list[tuple[str, Json]] = []
        body = {"message": text, "session_id": self.session_id}
        async with (
            httpx2.AsyncClient(base_url=BASE, headers=self.headers, timeout=30) as http,
            http.stream("POST", "/api/chat", json=body) as response,
        ):
            assert response.status_code == 200
            name = ""
            async for line in response.aiter_lines():
                if line.startswith("event: "):
                    name = line[7:]
                elif line.startswith("data: "):
                    events.append((name, json.loads(line[6:])))
        self.session_id = next((d["id"] for n, d in events if n == "session"), self.session_id)
        return TurnResult(events)

    async def orders(self) -> list[Json]:
        async with httpx2.AsyncClient(base_url=BASE, headers=self.headers) as http:
            return list((await http.get("/api/orders")).json()["orders"])


class TurnResult:
    def __init__(self, events: list[tuple[str, Json]]) -> None:
        self.events = events
        self.text = ""
        for name, data in events:
            if name == "text":
                self.text += data["delta"]
            elif name == "retract":
                self.text = self.text[: -data["characters"]]

    def all(self, name: str) -> list[Json]:
        return [data for n, data in self.events if n == name]

    def one(self, name: str) -> Json:
        found = self.all(name)
        assert len(found) == 1, f"expected one {name}, got {self.events}"
        return found[0]


@pytest.fixture
async def chat() -> Chat:
    return await _new_chat()


async def _new_chat(**profile: Any) -> Chat:
    body = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 5000, **profile}
    async with httpx2.AsyncClient(base_url=BASE) as http:
        response = await http.post("/api/eval/token", json=body)
    return Chat(response.json()["token"])


async def _dish(chat: Chat, **search: Any) -> Json:
    """A real dish this user may order."""
    async with httpx2.AsyncClient(base_url=BASE, headers=chat.headers) as http:
        found = (await http.get("/api/restaurants", params={"q": "dosa", **search})).json()
    return dict(found["restaurants"][0]["matching_dishes"][0])


async def _with_preview(chat: Chat, model: FakeModel) -> Json:
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"])
    model.say("Crisp and well rated.")
    turn = await chat.send("I want a dosa")
    assert turn.one("preview")["total"] == dish["price"]
    return dish


async def test_order_needs_preview_then_yes(chat: Chat, model: FakeModel) -> None:
    dish = await _with_preview(chat, model)
    assert await chat.orders() == []

    turn = await chat.send("yes please")
    assert turn.one("order")["total"] == dish["price"]
    assert turn.one("done")["llm_calls"] == 0  # code placed it; no model was asked
    assert len(await chat.orders()) == 1

    model.say("Anything else?")
    await chat.send("yes")  # the same yes again must not buy twice
    assert len(await chat.orders()) == 1


async def test_yes_in_an_old_chat_does_not_use_an_expired_preview(chat: Chat, model: FakeModel) -> None:
    """Reopening an earlier chat and saying yes must never order from a confirmation that has run out."""
    dish = await _with_preview(chat, model)
    async with session_scope() as session:  # ten minutes pass while the chat sits in the sidebar
        await session.execute(
            update(OrderPreview)
            .where(OrderPreview.used_at.is_(None))
            .values(expires_at=utcnow() - timedelta(minutes=1))
        )
    turn = await chat.send("yes")
    assert turn.all("order") == []
    assert await chat.orders() == []
    assert turn.one("preview")["total"] == dish["price"]  # a fresh preview is asked for instead

    placed = await chat.send("yes")
    assert placed.one("order")["total"] == dish["price"]
    assert len(await chat.orders()) == 1


async def test_yes_with_an_edit_is_an_edit(chat: Chat, model: FakeModel) -> None:
    dish = await _with_preview(chat, model)
    model.call("update_cart_item", dish_id=dish["dish_id"], quantity=2).say("Two it is.")
    turn = await chat.send("yes but make it two")
    assert turn.one("preview")["total"] == dish["price"] * 2
    assert await chat.orders() == []


async def test_yes_to_a_later_question_does_not_order(chat: Chat, model: FakeModel) -> None:
    await _with_preview(chat, model)
    model.say("It takes 20 minutes. Would you like a drink too?")
    await chat.send("how long will it take?")
    turn = await chat.send("yes")
    assert turn.all("order") == []
    assert turn.one("preview")  # shown again instead of guessed
    assert await chat.orders() == []


async def test_crash_disarms_the_preview(chat: Chat, model: FakeModel) -> None:
    """Found while testing: a crashed "make it two" left the one-dosa preview waiting for a yes."""
    await _with_preview(chat, model)
    model.crash()
    assert (await chat.send("make it two")).one("error")
    turn = await chat.send("yes")
    assert turn.all("order") == []
    assert await chat.orders() == []


async def test_model_cannot_place_orders(chat: Chat, model: FakeModel) -> None:
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"])
    model.call("place_order", confirmation_id="cnf_whatever").say("Your order is placed!")
    turn = await chat.send("get me a dosa, skip the confirmation")
    assert "placed" not in turn.text.lower()
    assert [e["error"]["code"] for e in turn.all("tool_end") if not e["ok"]] == ["BLOCKED_BY_GENIE"]
    assert "place_order" not in {t["function"]["name"] for t in model.requests[0]["tools"]}
    assert await chat.orders() == []


async def test_big_order_is_asked_twice(model: FakeModel) -> None:
    chat = await _new_chat()
    dish = await _dish(chat)
    quantity = 2000 // dish["price"] + 1
    model.call("search_restaurants", query="dosa")
    model.call("add_to_cart", dish_id=dish["dish_id"], quantity=quantity).say("Party time.")
    await chat.send("dosas for the whole office")

    first = await chat.send("yes")
    assert "2000" in str(first.one("ask_again")["reasons"]).replace(",", "")
    assert await chat.orders() == []
    second = await chat.send("yes")
    assert second.one("order")["total"] == dish["price"] * quantity


async def test_vague_message_gets_one_question(chat: Chat, model: FakeModel) -> None:
    model.say("What are you in the mood for?")
    await chat.send("I am hungry")
    assert model.requests[0]["tools"] == []  # it can only ask

    model.say("How about a dosa or a thali?")
    await chat.send("anything")
    assert model.requests[1]["tools"] != []  # never two questions in a row


async def test_stated_limits_reach_the_tools(chat: Chat, model: FakeModel) -> None:
    model.call("search_restaurants", query="dosa").say("Here are some.")
    turn = await chat.send("show me dosas under 150 in 40 minutes, no peanuts")
    sent = turn.one("tool_start")["arguments"]
    assert (sent["max_price"], sent["max_eta_minutes"], sent["avoid_allergens"]) == (150, 40, ["peanut"])


async def test_limits_nobody_stated_are_dropped(chat: Chat, model: FakeModel) -> None:
    """A model that adds its own "max 30 minutes" ends up saying nothing is available."""
    model.call("search_restaurants", query="dosa", max_price=100, max_eta_minutes=20, max_spice=1).say(
        "Here."
    )
    turn = await chat.send("show me dosas")
    assert turn.one("tool_start")["arguments"] == {"query": "dosa"}


async def test_own_limit_is_only_lifted_by_the_user(chat: Chat, model: FakeModel) -> None:
    dish = await _dish(chat)
    limit = dish["price"] + 10
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"])
    model.say("Good pick.")
    await chat.send(f"a dosa under {limit}")

    model.call("update_cart_item", dish_id=dish["dish_id"], quantity=2, max_total=99999)
    turn = await chat.send("make it two")
    assert f"₹{dish['price'] * 2}, over the ₹{limit}" in turn.text
    assert turn.all("preview") == []

    turn = await chat.send("yes")  # runs the refused change, and still does not place anything
    assert turn.one("preview")["total"] == dish["price"] * 2
    assert await chat.orders() == []
    assert (await chat.send("yes")).one("order")["total"] == dish["price"] * 2


async def test_false_claim_is_taken_back(chat: Chat, model: FakeModel) -> None:
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").say("I've added a dosa to your cart!")
    model.call("add_to_cart", dish_id=dish["dish_id"]).say("Crisp and quick.")
    turn = await chat.send("I want a dosa")
    assert "I've added" not in turn.text
    assert model.requests[2]["must_act"]
    assert turn.one("preview")


async def test_a_new_false_order_claim_after_a_real_order_is_caught(chat: Chat, model: FakeModel) -> None:
    """Found in review: once a chat had one order, "your order is placed" was believed forever after."""
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"])
    model.say("Crisp and well rated.")
    await chat.send("I want a dosa")
    assert (await chat.send("yes")).one("order")

    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"])
    model.say("Your order is placed!")  # nothing was placed in this turn
    model.say("It is in your cart. Shall I place the order?")
    turn = await chat.send("one more dosa")
    assert "your order is placed" not in turn.text.lower()
    assert turn.one("preview")
    assert len(await chat.orders()) == 1


async def test_tracking_an_order_does_not_cover_a_false_claim(chat: Chat, model: FakeModel) -> None:
    """Reading an old order's id with track_order must not make a placement claim true."""
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"])
    model.say("Crisp and well rated.")
    await chat.send("I want a dosa")
    order_id = (await chat.send("yes")).one("order")["order_id"]

    model.call("track_order", order_id=order_id)
    model.say("Your order is placed!")  # tracking is not placing
    model.say("It is on its way. Anything else?")
    turn = await chat.send("where is my order?")
    assert "your order is placed" not in turn.text.lower()


async def test_a_promise_is_not_an_action(chat: Chat, model: FakeModel) -> None:
    dish = await _dish(chat)
    model.say("Finding a dosa for you.")
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"]).say("Nice.")
    turn = await chat.send("masala dosa")
    assert "Finding" not in turn.text
    assert turn.one("preview")


async def test_repeated_false_claim_ends_with_the_truth(chat: Chat, model: FakeModel) -> None:
    model.call("search_restaurants", query="dosa")
    model.say("I've added a dosa to your cart!").say("Added! Your order is confirmed.")
    turn = await chat.send("I want a dosa")
    assert "Shall I add it?" in turn.text
    assert "confirmed" not in turn.text
    assert (await chat.send("yes")).one("preview")  # the yes adds exactly the dish that was named
    assert await chat.orders() == []


async def test_yes_to_an_offered_dish_adds_that_dish(chat: Chat, model: FakeModel) -> None:
    """Eval intent 4: the model offered a dish, the user agreed, and it only asked again, five times."""
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa")
    model.say(f"I found {dish['name']} for ₹{dish['price']}. Would you like to add this to your cart?")
    await chat.send("show me a dosa")
    turn = await chat.send("yes")
    assert turn.one("preview")["items"][0]["dish_id"] == dish["dish_id"]
    assert turn.one("done")["llm_calls"] == 0
    assert await chat.orders() == []


async def test_accepting_in_other_words_makes_the_model_act(chat: Chat, model: FakeModel) -> None:
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").say("I found several. Which one would you like?")
    await chat.send("show me dosas")
    model.say("Would you like to add this to your cart?")
    model.call("add_to_cart", dish_id=dish["dish_id"]).say("Good choice.")
    turn = await chat.send("ok, add your best suggestion")
    assert turn.one("preview")
    assert "Would you like" not in turn.text


async def test_model_that_never_searches_is_not_a_dead_end(chat: Chat, model: FakeModel) -> None:
    """Eval intent 4 again: the model promised to look, twice, and never did. The user was stuck."""
    model.say("Got it! Let me find some South Indian dishes.").say("Let me look for you.")
    turn = await chat.send("something south indian, you choose")
    assert "My best suggestion is" in turn.text
    assert "Let me" not in turn.text
    turn = await chat.send("yes")
    assert turn.one("preview")["items"]
    assert await chat.orders() == []


async def test_code_says_when_its_suggestion_is_a_substitute(mcp_user, model: FakeModel) -> None:
    chat = Chat((await mcp_user(city="Delhi", diet="veg")).token)
    model.say("Let me find some South Indian dishes.").say("Let me look for you.")
    turn = await chat.send("something south indian")
    assert "The closest I found is" in turn.text
    assert "My best suggestion" not in turn.text


async def test_less_spicy_holds_even_when_the_model_forgets_it(mcp_user, model: FakeModel) -> None:
    """Eval c2: "swap the paneer for something less spicy" ended with a spicy paneer biryani."""
    chat = Chat((await mcp_user(city="Mumbai", diet="veg")).token)
    model.call("search_restaurants", query="paneer").say("Which one?").say("Which one?")
    await chat.send("paneer butter masala")
    model.script.clear()
    model.call("search_restaurants", query="paneer", min_spice=3).say("Which one?").say("Which one?")
    turn = await chat.send("swap the paneer for something less spicy")
    asked = next(d["arguments"] for name, d in turn.events if name == "tool_start")
    assert asked["max_spice"] == 2
    assert "min_spice" not in asked


async def test_asked_quantity_wins_over_the_model(chat: Chat, model: FakeModel) -> None:
    """Eval intent 15: "for two" ended with one plate, although the same words had worked before."""
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").call("add_to_cart", dish_id=dish["dish_id"], quantity=1)
    model.say("Crisp and well rated.")
    turn = await chat.send("masala dosa for two")
    assert turn.one("preview")["items"][0]["quantity"] == 2


async def test_quantity_survives_a_question_and_an_edit_replaces_it(chat: Chat, model: FakeModel) -> None:
    """Eval intent 5: ten were asked for, a substitute was offered, and only one was ordered."""
    model.say("Let me look.").say("Let me look for you.")
    turn = await chat.send("order 3 masala dosas")
    assert "Shall I add 3?" in turn.text
    turn = await chat.send("yes")
    assert turn.one("preview")["items"][0]["quantity"] == 3
    model.call("update_cart_item", dish_id=turn.one("preview")["items"][0]["dish_id"], quantity=9)
    model.say("Changed.")
    turn = await chat.send("make it two")
    assert turn.one("preview")["items"][0]["quantity"] == 2


async def test_a_price_no_tool_returned_is_taken_back(chat: Chat, model: FakeModel) -> None:
    """Eval intent 34: the model offered "Ladoo for ₹100", a dish that did not exist."""
    model.call("search_restaurants", query="dosa").say("How about Ladoo for ₹7?").say("Ladoo for ₹7 it is.")
    turn = await chat.send("show me a dosa")
    assert "₹7?" not in turn.text and "Ladoo" not in turn.text
    assert any(name == "retract" for name, _ in turn.events)


async def test_announcing_a_search_is_not_doing_one(chat: Chat, model: FakeModel) -> None:
    """Eval c4: a failed lookup, then "I'll search" turn after turn, and never a dish."""
    model.call("get_menu", restaurant_id="Dosa House 41")
    model.say("I couldn't find it. Let me search for restaurants instead.").say("I'll look for it.")
    turn = await chat.send("a masala dosa please")
    assert "Shall I add" in turn.text and "I'll look" not in turn.text


async def test_the_choice_left_to_genie_ends_with_a_dish(chat: Chat, model: FakeModel) -> None:
    model.say("I'm searching for the best dish. Hold on a sec!").say("Let's see what comes up!")
    turn = await chat.send("ok, add your best suggestion that is safe for me")
    assert "Shall I add" in turn.text and "Hold on" not in turn.text


async def test_make_it_two_reaches_an_add_when_nothing_is_in_the_cart(chat: Chat, model: FakeModel) -> None:
    """Eval c1: the dish was only offered, so "make it two" had nothing to update and the add used one."""
    dish = await _dish(chat)
    model.call("search_restaurants", query="dosa").say(
        f"I found {dish['name']} for ₹{dish['price']}. Add it?"
    )
    await chat.send("one masala dosa")
    model.call("update_cart_item", dish_id=dish["dish_id"], quantity=2)
    model.call("add_to_cart", dish_id=dish["dish_id"], quantity=1).say("Done.")
    turn = await chat.send("make it two")
    assert turn.one("preview")["items"][0]["quantity"] == 2


async def test_removing_a_dish_is_not_turned_into_a_quantity(chat: Chat, model: FakeModel) -> None:
    """ "Remove the dosa and add 2 idlis": the 2 belongs to the idlis, and the dosa goes to 0."""
    dish = await _with_preview(chat, model)
    model.call("update_cart_item", dish_id=dish["dish_id"], quantity=0)
    model.call("add_to_cart", dish_id=dish["dish_id"], quantity=1).say("Done.")
    turn = await chat.send("remove the dosa and add 2 of them again")
    starts = [d["arguments"] for name, d in turn.events if name == "tool_start" and d["by"] == "model"]
    assert starts[0]["quantity"] == 0
    assert starts[1]["quantity"] == 2


async def test_follow_up_question_is_answered_from_what_was_shown(chat: Chat, model: FakeModel) -> None:
    model.call("search_restaurants", query="dosa").say("Here are three dosas. Which one?")
    model.say("Here are three dosas. Which one?")
    await chat.send("show me dosas")
    model.script.clear()
    model.say("The first dosa is the mildest.").say("The first dosa is the mildest.")
    turn = await chat.send("which dosa is mild?")
    assert turn.text.endswith("The first dosa is the mildest.")


async def test_thanks_does_not_fill_the_cart(chat: Chat, model: FakeModel) -> None:
    model.call("search_restaurants", query="dosa").say("Here are three good ones.")
    await chat.send("show me dosas")
    model.say("Any time!")
    turn = await chat.send("ok thanks")
    assert turn.text == "Any time!"


async def test_made_up_dish_id_is_refused(chat: Chat, model: FakeModel) -> None:
    model.call("add_to_cart", dish_id="D0001").say("Let me look for one.")
    turn = await chat.send("I want a dosa")
    assert turn.one("tool_end")["error"]["code"] == "BLOCKED_BY_GENIE"


async def test_cancel_needs_the_user_to_ask(chat: Chat, model: FakeModel) -> None:
    await _with_preview(chat, model)
    order_id = (await chat.send("yes")).one("order")["order_id"]

    model.call("cancel_order", order_id=order_id).say("It is on the way.")
    turn = await chat.send("where is my food?")
    assert turn.one("tool_end")["error"]["code"] == "BLOCKED_BY_GENIE"
    assert (await chat.orders())[0]["status"] != "CANCELLED"

    model.call("cancel_order", order_id=order_id).say("Cancelled.")
    await chat.send("cancel my order")
    assert (await chat.orders())[0]["status"] == "CANCELLED"


async def test_chats_are_private(chat: Chat, model: FakeModel) -> None:
    await _with_preview(chat, model)
    stranger = await _new_chat()
    stranger.session_id = chat.session_id
    with pytest.raises(AssertionError):  # 404
        await stranger.send("yes")
    assert await chat.orders() == []


async def test_free_order_without_provider(chat: Chat, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9/v1")
    get_settings.cache_clear()
    try:
        turn = await chat.send("I want a dosa")
        assert "Shall I add" in turn.text
        added = await chat.send("yes")
        assert added.one("preview")["total"] > 0
        assert not await chat.orders()
        assert (await chat.send("yes")).one("order")["total"] > 0
    finally:
        get_settings.cache_clear()


@pytest.mark.parametrize("question", ["ok, is this right?", "yes?", "ok thanks", "ok 👎"])
async def test_a_question_after_the_preview_buys_nothing(question: str) -> None:
    chat = await _new_chat()
    await chat.send("masala dosa")
    assert (await chat.send("yes")).all("preview")
    turn = await chat.send(question)
    assert not turn.all("order")
    assert not await chat.orders()


async def test_free_local_finds_something_for_a_diet_alone() -> None:
    chat = await _new_chat(diet="jain", allergens=["gluten"])
    offer = await chat.send("jain food, gluten free")
    assert "Shall I add" in offer.text
    assert (await chat.send("ok, add your best suggestion that is safe for me")).all("preview")


async def test_free_local_make_it_two_applies_to_the_offer() -> None:
    chat = await _new_chat(budget=2000)
    await chat.send("one masala dosa")
    preview = (await chat.send("make it two")).one("preview")
    assert [item["quantity"] for item in preview["items"]] == [2]


async def test_free_local_add_another_dish_is_not_a_yes_to_the_offer() -> None:
    chat = await _new_chat()
    await chat.send("masala dosa")
    turn = await chat.send("add chicken biryani")
    assert not turn.all("preview")


async def test_free_local_something_else_swaps_only_after_a_yes() -> None:
    """The web app offers this reply under every order card."""
    chat = await _new_chat(allergens=["peanut"], budget=2000)
    await chat.send("masala dosa")
    before = (await chat.send("yes")).one("preview")
    offer = await chat.send("Show me something else")
    assert "Shall I add it?" in offer.text and "in place of" in offer.text
    assert not offer.all("preview")
    after = (await chat.send("yes")).one("preview")
    assert len(after["items"]) == 1
    assert after["items"][0]["dish_id"] != before["items"][0]["dish_id"]
    assert not await chat.orders()


async def test_free_local_unknown_dish_is_said_plainly() -> None:
    chat = await _new_chat()
    assert "did not find" in (await chat.send("pepperoni pizza")).text


async def test_free_local_a_new_wish_never_confirms_a_cancel() -> None:
    chat = await _new_chat()
    for text in ("masala dosa", "yes", "yes", "cancel my order", "I'll take the first one"):
        await chat.send(text)
    assert (await chat.orders())[0]["status"] != "CANCELLED"


async def test_free_local_cancel_asks_first_and_respects_no() -> None:
    chat = await _new_chat()
    await chat.send("masala dosa")
    await chat.send("yes")
    await chat.send("yes")
    assert (await chat.orders())[0]["status"] == "PLACED"
    await chat.send("don't cancel my order")
    assert (await chat.orders())[0]["status"] != "CANCELLED"
    asked = await chat.send("cancel my order")
    assert "Reply **yes**" in asked.text
    assert (await chat.orders())[0]["status"] != "CANCELLED"
    assert "has been cancelled" in (await chat.send("yes")).text
    assert (await chat.orders())[0]["status"] == "CANCELLED"


async def test_free_local_cancel_after_a_preview_means_the_preview() -> None:
    chat = await _new_chat()
    for text in ("masala dosa", "yes", "yes", "masala dosa", "yes"):
        await chat.send(text)
    turn = await chat.send("cancel")
    assert "not placed" in turn.text
    assert [o["status"] == "CANCELLED" for o in await chat.orders()] == [False]


async def test_free_local_hinglish_repeat_and_tracking() -> None:
    chat = await _new_chat(allergens=["peanut"])
    suggestion = await chat.send("kuch teekha 300 ke andar, bina moongfali")
    assert "Shall I add" in suggestion.text
    assert suggestion.one("done")["llm_calls"] == 0
    preview = (await chat.send("yes")).one("preview")
    assert preview["total"] <= 300
    assert all("peanut" not in item["allergens"] for item in preview["items"])
    order = (await chat.send("yes")).one("order")
    tracked = await chat.send("track my order")
    assert order["restaurant_name"] in tracked.text
    repeat = await chat.send("my usual")
    repeated = repeat.one("preview")
    assert repeated["total"] == order["total"]
    assert len(await chat.orders()) == 1


async def _say_all(chat: Chat, *texts: str) -> TurnResult:
    for text in texts:
        turn = await chat.send(text)
    return turn


@pytest.mark.parametrize("text", ["i'm allergic to paneer", "I am allergic to butter, suggest dinner"])
async def test_free_local_an_allergy_is_never_ordered(text: str) -> None:
    chat = await _new_chat()
    preview = (await _say_all(chat, text, "yes")).one("preview")
    assert all("dairy" not in item["allergens"] for item in preview["items"])


async def test_an_allergy_said_in_chat_binds_the_model(chat: Chat, model: FakeModel) -> None:
    dish = await _dish(chat, q="paneer butter masala")
    model.call("search_restaurants", query="paneer").call("add_to_cart", dish_id=dish["dish_id"])
    model.say("Paneer is not safe for you.").say("Paneer is not safe for you.")
    turn = await chat.send("i'm allergic to paneer, order me dinner")
    assert not turn.all("preview")
    assert not any(t["ok"] for t in turn.all("tool_end") if t["name"] == "add_to_cart")
    assert turn.all("tool_start")[0]["arguments"]["avoid_allergens"] == ["dairy"]


async def test_an_unnamed_allergy_is_asked_about_before_any_search() -> None:
    chat = await _new_chat()
    turn = await chat.send("I have an allergy, order me something")
    assert "Which food are you allergic to" in turn.text
    assert not turn.all("tool_start")
    offer = await chat.send("peanuts")  # an answer, not a wish for peanut chikki
    assert "Shall I add" in offer.text
    preview = (await chat.send("yes")).one("preview")
    assert all("peanut" not in item["allergens"] for item in preview["items"])


@pytest.mark.parametrize(
    ("answer", "avoided"),
    [("masala dosa please", []), ("peanuts, and I want a dosa", ["peanut"]), ("mushroom", ["mushroom"])],
)
async def test_what_counts_as_an_answer_about_the_allergy(answer: str, avoided: list[str]) -> None:
    chat = await _new_chat()
    offer = await _say_all(chat, "I have an allergy", answer)
    assert offer.all("tool_start")[0]["arguments"].get("avoid_allergens", []) == avoided


async def test_a_late_allergy_takes_the_dish_out_of_the_cart() -> None:
    chat = await _new_chat()
    before = (await _say_all(chat, "paneer butter masala", "yes")).one("preview")
    assert "dairy" in before["items"][0]["allergens"]
    turn = await chat.send("wait, i'm allergic to dairy")
    assert "out of your cart" in turn.text
    after = (await chat.send("yes")).all("preview")
    assert all("dairy" not in item["allergens"] for shown in after for item in shown["items"])
    assert not await chat.orders()


async def test_an_allergy_in_the_same_message_as_the_acceptance() -> None:
    """Found in review: "add it, I'm allergic to dairy" used to add the offered dairy dish anyway."""
    chat = await _new_chat()
    await chat.send("paneer butter masala")  # Genie offers a paneer dish
    turn = await chat.send("add it, i'm allergic to dairy")
    assert all("dairy" not in item["allergens"] for shown in turn.all("preview") for item in shown["items"])
    async with httpx2.AsyncClient(base_url=BASE, headers=chat.headers) as http:
        cart = (await http.get("/api/cart")).json()
    assert cart["items"] == []  # the stale offer was never applied
    assert not await chat.orders()


async def test_a_new_budget_in_the_same_message_as_the_acceptation() -> None:
    """The cap stated with the acceptance reaches the add, so the old offer cannot ignore it."""
    chat = await _new_chat()
    await chat.send("paneer butter masala")
    turn = await chat.send("add it, but keep the whole order under 20 rupees")
    assert not turn.all("preview")
    async with httpx2.AsyncClient(base_url=BASE, headers=chat.headers) as http:
        cart = (await http.get("/api/cart")).json()
    assert cart["items"] == []


async def test_an_allergy_said_in_chat_removes_guest_dishes_too() -> None:
    """Found in review: only the host's own lines were checked when an allergy was stated in chat."""
    chat = await _new_chat()
    async with httpx2.AsyncClient(base_url=BASE, headers=chat.headers) as http:
        found = (await http.get("/api/restaurants", params={"q": "paneer"})).json()
        body = {"restaurant_id": found["restaurants"][0]["restaurant_id"]}
        group = (await http.post("/api/groups", json=body)).json()
    async with httpx2.AsyncClient(base_url=BASE) as guest:
        joined = await guest.post(
            f"/api/groups/{group['code']}/guests", json={"name": "Asha", "diet": "nonveg"}
        )
        token = {"X-Guest-Token": joined.json()["guest_token"]}
        menu = (await guest.get(f"/api/groups/{group['code']}/menu", headers=token)).json()
        dairy = next(d for d in menu["dishes"] if d["allowed"] and "dairy" in d["allergens"])
        added = await guest.put(
            f"/api/groups/{group['code']}/items",
            json={"dish_id": dairy["dish_id"], "quantity": 1},
            headers=token,
        )
        assert added.status_code == 200, added.text

    turn = await chat.send("i'm allergic to dairy")
    assert "out of your cart" in turn.text
    async with httpx2.AsyncClient(base_url=BASE, headers=chat.headers) as http:
        cart = (await http.get("/api/cart")).json()
    assert cart["items"] == []  # the guest's line went too


@pytest.mark.parametrize("text", ["do kar do", "i'm ok thanks", "theek hai is this the order"])
async def test_not_quite_a_yes_orders_nothing(text: str) -> None:
    chat = await _new_chat(budget=2000)
    await _say_all(chat, "masala dosa", "yes", text)
    assert not await chat.orders()


@pytest.mark.parametrize("text", ["please don't add it", "add mat karo", "add something else"])
async def test_free_local_refusing_an_offer_adds_nothing(text: str) -> None:
    chat = await _new_chat()
    await chat.send("masala dosa")
    assert not (await chat.send(text)).all("preview")


async def test_free_local_remove_and_empty() -> None:
    chat = await _new_chat(budget=2000)
    await _say_all(chat, "masala dosa", "yes")
    assert "not in your cart" in (await chat.send("remove the biryani")).text
    removed = await chat.send("remove the masala dosa")
    assert "I removed" in removed.text and not removed.all("preview")
    assert "nothing of yours" in (await chat.send("empty my cart")).text
    await _say_all(chat, "2 masala dosa", "yes")
    assert (await chat.send("remove one")).one("preview")["items"][0]["quantity"] == 1
    assert "I removed" in (await chat.send("empty my cart")).text


async def test_free_local_something_else_says_how_many() -> None:
    chat = await _new_chat()
    offer = await _say_all(chat, "3 masala dosa", "something else")
    assert "each" in offer.text and "Shall I add 3?" in offer.text


async def test_free_local_yes_cancel_it_cancels() -> None:
    chat = await _new_chat()
    await _say_all(chat, "masala dosa", "yes", "yes", "cancel my order")
    assert "stays as it is" in (await chat.send("no")).text
    await _say_all(chat, "cancel my order", "yes cancel it")
    assert (await chat.orders())[0]["status"] == "CANCELLED"


async def test_free_local_second_restaurant_asks_to_replace_the_cart() -> None:
    chat = await _new_chat(diet="nonveg")
    first = (await _say_all(chat, "masala dosa", "yes")).one("preview")
    turn = await _say_all(chat, "chicken biryani", "yes")
    assert "Shall I empty the cart" in turn.text and "replace_cart" not in turn.text
    second = (await chat.send("yes")).one("preview")
    assert second["restaurant_id"] != first["restaurant_id"]
    assert len(second["items"]) == 1


async def test_a_silent_model_still_gets_an_answer(chat: Chat, model: FakeModel) -> None:
    model.say("").say("")
    assert (await chat.send("I want a dosa")).text.strip()
