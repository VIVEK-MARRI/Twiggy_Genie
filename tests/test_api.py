"""Accounts, isolation between users, and the eval token contract over REST."""

import asyncio
import json
import secrets
import time
from collections import deque

import httpx
import pytest

from twiggy import service
from twiggy.api import auth as auth_api
from twiggy.api import commerce
from twiggy.config import ROOT, Settings
from twiggy.db import session_scope
from twiggy.domain.errors import DomainError
from twiggy.events import subscribe
from twiggy.models import Order, User
from twiggy.security import RateLimiter
from twiggy.seed import TEST_LOGIN_PASSWORD, TEST_LOGINS, seed_test_logins


def signup_body(**changes) -> dict:
    return {
        "email": f"{secrets.token_hex(6)}@example.com",
        "password": "correct horse battery",
        "name": "Asha",
        "city": "Pune",
        "address": "12 FC Road",
        "diet": "veg",
        "allergens": ["peanut"],
        "default_budget": 400,
    } | changes


async def test_signup_login_and_logout(http):
    body = signup_body()
    created = await http.post("/api/auth/signup", json=body)
    assert created.status_code == 201
    cookie = created.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "password" not in created.text

    assert (await http.get("/api/profile")).json()["diet"] == "veg"
    await http.post("/api/auth/logout")
    assert (await http.get("/api/profile")).status_code == 401
    login = {"email": body["email"].upper(), "password": body["password"]}
    assert (await http.post("/api/auth/login", json=login)).status_code == 200
    assert (await http.get("/api/profile")).status_code == 200


async def test_logout_ends_the_session_on_the_server(http):
    await http.post("/api/auth/signup", json=signup_body())
    token = http.cookies["twiggy_session"]
    await http.post("/api/auth/logout")
    replay = await http.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert replay.status_code == 401


async def test_wrong_password_and_unknown_email_look_the_same(http):
    body = signup_body()
    await http.post("/api/auth/signup", json=body)
    wrong = await http.post("/api/auth/login", json={"email": body["email"], "password": "nope"})
    unknown = await http.post("/api/auth/login", json={"email": "no@one.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


async def test_test_users_cannot_log_in_with_a_password(http):
    demo = (await http.post("/api/auth/demo", json={"diet": "veg"})).json()
    reply = await http.post("/api/auth/login", json={"email": demo["email"], "password": ""})
    assert reply.status_code == 401


@pytest.mark.parametrize(
    "bad",
    [
        {"diet": "carnivore"},
        {"city": "Paris"},
        {"password": "short"},
        {"email": "not-an-email"},
        {"default_budget": -5},
        {"lat": 28.6, "lng": 77.2},  # Delhi coordinates for a Pune account
    ],
)
async def test_signup_rejects_bad_input(http, bad):
    assert (await http.post("/api/auth/signup", json=signup_body(**bad))).status_code == 422


async def test_duplicate_email_is_refused(http):
    body = signup_body()
    await http.post("/api/auth/signup", json=body)
    assert (await http.post("/api/auth/signup", json=body)).json()["error"]["code"] == "EMAIL_TAKEN"


async def test_profile_change_applies_to_the_open_cart(http):
    await http.post("/api/auth/signup", json=signup_body(city="Bengaluru", allergens=[]))
    menu = (await http.get("/api/restaurants/R001/menu")).json()
    lemon_rice = next(d for d in menu["dishes"] if "peanut" in d["allergens"])
    added = await http.post("/api/cart/items", json={"dish_id": lemon_rice["dish_id"]})
    assert added.status_code == 200
    await http.patch("/api/profile", json={"allergens": ["peanut"]})
    preview = await http.post("/api/orders/preview")
    assert preview.json()["error"]["code"] == "DISH_BLOCKED"


async def test_profile_update_accepts_budget_aliases(http):
    await http.post("/api/auth/signup", json=signup_body())
    for key, amount in (("budget", 750), ("max_budget", 900)):
        updated = await http.patch("/api/profile", json={key: amount})
        assert updated.status_code == 200
        assert updated.json()["default_budget"] == amount


async def test_personal_mcp_token_can_be_revoked(http):
    await http.post("/api/auth/signup", json=signup_body())
    made = (await http.post("/api/tokens", json={"label": "Claude"})).json()
    outsider = {"Authorization": f"Bearer {made['token']}"}
    async with httpx.AsyncClient(base_url=http.base_url, headers=outsider) as assistant:
        assert (await assistant.get("/api/cart")).status_code == 200
        listed = (await http.get("/api/tokens")).json()
        assert made["token"] not in str(listed)
        await http.delete(f"/api/tokens/{listed[0]['id']}")
        assert (await assistant.get("/api/cart")).status_code == 401


@pytest.mark.parametrize(
    ("profile", "diet", "allergens", "city", "budget"),
    [
        (
            {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500},
            "veg",
            ["peanut"],
            "Bengaluru",
            500,
        ),
        ({"diet": "Non-Veg", "city": "bangalore"}, "nonveg", [], "Bengaluru", None),
        ({"diet": "jain", "allergens": [], "city": "Delhi"}, "jain", [], "Delhi", None),
        ({"diet": "eggetarian", "allergens": None}, "eggetarian", [], "Bengaluru", None),
        (
            {
                "diet": "non-veg",
                "allergens": ["peanuts", "tree nuts"],
                "city": "Pune",
                "default_budget": 350,
            },
            "nonveg",
            ["peanut", "tree_nut"],
            "Pune",
            350,
        ),
        (
            {"diet": "vegan", "allergens": "peanuts", "city": "Mumbai"},
            "veg",
            ["dairy", "egg", "peanut"],
            "Mumbai",
            None,
        ),
        (
            {"diet": "eggitarian", "allergens": ["mustard", "none"], "max_budget": 650},
            "eggetarian",
            ["mustard"],
            "Bengaluru",
            650,
        ),
        (
            {"allergens": "peanut, milk", "budget": "500", "unexpected": "ignored"},
            "nonveg",
            ["dairy", "peanut"],
            "Bengaluru",
            500,
        ),
    ],
)
async def test_eval_token_contract(http, profile, diet, allergens, city, budget):
    response = await http.post("/api/eval/token", json=profile)
    assert response.status_code == 200
    assert list(response.json()) == ["token"]
    auth = {"Authorization": f"Bearer {response.json()['token']}"}
    saved = (await http.get("/api/profile", headers=auth)).json()
    assert (saved["diet"], saved["allergens"], saved["city"], saved["default_budget"]) == (
        diet,
        allergens,
        city,
        budget,
    )


async def test_eval_token_defaults_accept_no_body_null_or_blank_address(http):
    for body in (None, {"address": "   "}):
        response = await http.post("/api/eval/token", json=body)
        assert response.status_code == 200, response.text
        auth = {"Authorization": f"Bearer {response.json()['token']}"}
        saved = (await http.get("/api/profile", headers=auth)).json()
        assert (saved["diet"], saved["city"], saved["address"]) == (
            "nonveg",
            "Bengaluru",
            "City centre, Bengaluru",
        )
    assert (await http.post("/api/eval/token")).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"diet": "carnivore"},
        {"city": "Paris"},
        {"budget": 0},
        {"budget": 100_001},
        {"allergens": {"peanut": True}},
        {"allergens": [123]},
        {"allergens": ["x" * 81]},
        {"allergens": ["peanut"] * 21},
        {"address": "ab"},
        {"lat": 91},
        {"lng": 181},
    ],
)
async def test_eval_token_rejects_malformed_profiles(http, body):
    assert (await http.post("/api/eval/token", json=body)).status_code == 422


async def test_eval_token_refuses_coordinates_outside_the_city(http):
    response = await http.post("/api/eval/token", json={"city": "Pune", "lat": 28.6, "lng": 77.2})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "LOCATION_OUTSIDE_CITY"


async def test_eval_token_can_be_disabled(http, settings):
    settings(eval_token_enabled=False)
    assert (await http.post("/api/eval/token", json={})).status_code == 404


async def test_each_eval_token_is_a_fresh_user(http):
    tokens = [(await http.post("/api/eval/token", json={})).json()["token"] for _ in range(2)]
    ids = {
        (await http.get("/api/profile", headers={"Authorization": f"Bearer {t}"})).json()["id"]
        for t in tokens
    }
    assert len(ids) == 2


async def test_token_works_the_moment_it_is_returned(http, monkeypatch):
    """The commit must happen before the response, or a fast client gets a 401 for a new token."""
    from sqlalchemy.ext.asyncio import AsyncSession

    commit = AsyncSession.commit

    async def slow_commit(self) -> None:
        await asyncio.sleep(0.2)
        await commit(self)

    monkeypatch.setattr(AsyncSession, "commit", slow_commit)
    token = (await http.post("/api/eval/token", json={})).json()["token"]
    reply = await http.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
    assert reply.status_code == 200


async def test_unknown_api_path_is_json_404(http):
    assert (await http.get("/api/nope")).status_code == 404


async def test_changing_address_does_not_give_more_password_guesses(http):
    """Behind a proxy the caller's address comes from a header, so attackers can change it each time."""
    statuses = []
    for i in range(35):
        guess = {"email": "target@example.com", "password": f"guess-{i}"}
        faked = {"X-Forwarded-For": f"10.0.0.{i}"}
        statuses.append((await http.post("/api/auth/login", json=guess, headers=faked)).status_code)
    assert statuses[:5] == [401] * 5
    assert statuses[-1] == 429


async def test_every_page_carries_security_headers(http) -> None:
    for path in ("/api/health", "/api/restaurants", "/mcp"):  # fine, refused without login, and MCP
        headers = (await http.get(path)).headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert "default-src 'self'" in headers["content-security-policy"]
    # Swagger's page needs its CDN, so only that one page has no content policy.
    assert "content-security-policy" not in (await http.get("/api/docs")).headers


async def test_head_requests_work_for_uptime_monitors(http):
    assert (await http.head("/api/health")).status_code == 200
    page = await http.head("/login")
    assert page.status_code in (200, 404)  # 404 only when the web app is not built here
    assert page.status_code != 405


async def test_a_burst_of_requests_does_not_run_out_of_connections(http):
    token = (await http.post("/api/eval/token", json={})).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    replies = await asyncio.gather(*(http.get("/api/cart", headers=headers) for _ in range(60)))
    assert {r.status_code for r in replies} == {200}


async def test_large_bodies_are_refused(http):
    async def chunks():
        for _ in range(40):
            yield b" " * 16_384

    assert (await http.post("/api/eval/token", content=b" " * 400_000)).status_code == 413
    # A chunked upload states no length, so the limit is only known while reading it. It is
    # refused with a proper 413, not by cutting the connection.
    refused = await http.post("/api/eval/token", content=chunks())
    assert refused.status_code == 413
    assert refused.json()["error"]["code"] == "TOO_LARGE"


async def test_ready_checks_the_database(http):
    assert (await http.get("/api/ready")).json() == {"status": "ok"}


@pytest.mark.parametrize(
    ("given", "render", "used"),
    [
        ("", "https://twiggy-genie-u8uv.onrender.com", "https://twiggy-genie-u8uv.onrender.com"),
        ("", "", "http://localhost:8000"),
        ("twiggy-genie-u8uv.onrender.com/", "", "https://twiggy-genie-u8uv.onrender.com"),
        ("http://localhost:9000", "https://x.onrender.com", "http://localhost:9000"),
    ],
)
def test_public_url_survives_a_blank_dashboard_field(monkeypatch, given, render, used):
    monkeypatch.setenv("PUBLIC_URL", given)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", render)
    assert Settings(_env_file=None).public_url == used


def test_blank_database_url_says_what_to_do(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", " ")
    with pytest.raises(ValueError, match="DATABASE_URL is empty"):
        Settings(_env_file=None)


async def test_simulator_reports_when_it_can_rest(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    confirmation = (await user.call("preview_order"))["confirmation_id"]
    order = await user.call("place_order", confirmation_id=confirmation)
    assert await service.tick() is True
    await user.call("cancel_order", order_id=order["order_id"])


async def test_reading_an_order_that_moved_on_tells_the_open_tabs(mcp_user):
    user = await mcp_user()
    await user.call("add_to_cart", dish_id="D0001")
    confirmation = (await user.call("preview_order"))["confirmation_id"]
    placed = await user.call("place_order", confirmation_id=confirmation)
    async with session_scope() as session:
        order = await session.get_one(Order, placed["order_id"])
        order.schedule = dict.fromkeys(order.schedule, "2020-01-01T00:00:00+00:00")
        user_id = order.user_id
    with subscribe(user_id) as news:
        assert (await service.track(user_id)).status == "DELIVERED"
        assert news.get_nowait()["data"]["status"] == "DELIVERED"
        await service.track(user_id)
        assert news.empty()


async def _user(http: httpx.AsyncClient) -> dict[str, str]:
    """Headers for a new user. Eval tokens are used because signing up is limited to ten a minute."""
    body = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 2000}
    token = (await http.post("/api/eval/token", json=body)).json()["token"]
    return {"Authorization": f"Bearer {token}"}


async def _say(
    http: httpx.AsyncClient, headers: dict[str, str], text: str, session_id: str | None = None
) -> str:
    """Send one chat message, wait for the whole reply, and return the chat id."""
    found, name = session_id, ""
    async with http.stream(
        "POST", "/api/chat", json={"message": text, "session_id": session_id}, headers=headers
    ) as reply:
        assert reply.status_code == 200
        async for line in reply.aiter_lines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
                assert name != "error"
            elif line.startswith("data: ") and name == "session":
                found = json.loads(line.removeprefix("data: "))["id"]
    assert found is not None
    return found


async def test_chat_history_lists_opens_continues_and_deletes(http):
    me = await _user(http)
    assert (await http.get("/api/chat", headers=me)).json() == {"chats": []}

    first = await _say(http, me, "paneer butter masala")
    long_wish = "a light jain lunch for two, please, with plenty of detail so that the title must be cut"
    second = await _say(http, me, long_wish)
    await _say(http, me, "yes", first)  # continuing the first chat brings it back to the top

    chats = (await http.get("/api/chat", headers=me)).json()["chats"]
    assert [c["id"] for c in chats] == [first, second]
    assert chats[0]["title"] == "paneer butter masala"
    assert chats[1]["title"].endswith("…") and len(chats[1]["title"]) <= 60

    saved = (await http.get(f"/api/chat/{first}", headers=me)).json()["messages"]
    assert saved[0] == {"role": "user", "text": "paneer butter masala"}
    assert [m["text"] for m in saved if m["role"] == "user"] == ["paneer butter masala", "yes"]

    assert (await http.delete(f"/api/chat/{second}", headers=me)).status_code == 204
    assert [c["id"] for c in (await http.get("/api/chat", headers=me)).json()["chats"]] == [first]
    assert (await http.get(f"/api/chat/{second}", headers=me)).status_code == 404


async def test_chat_history_is_private_to_its_owner(http):
    owner, other = await _user(http), await _user(http)
    mine = await _say(http, owner, "masala dosa")

    assert (await http.get("/api/chat", headers=other)).json() == {"chats": []}
    assert (await http.get(f"/api/chat/{mine}", headers=other)).status_code == 404
    assert (await http.delete(f"/api/chat/{mine}", headers=other)).status_code == 404
    reply = await http.post("/api/chat", json={"message": "yes", "session_id": mine}, headers=other)
    assert reply.status_code == 404
    assert [c["id"] for c in (await http.get("/api/chat", headers=owner)).json()["chats"]] == [
        mine
    ]  # untouched


async def test_chat_history_needs_a_login(http):
    assert (await http.get("/api/chat")).status_code == 401
    assert (await http.delete("/api/chat/cht_x")).status_code == 401


@pytest.mark.parametrize("account", TEST_LOGINS, ids=lambda a: a["diet"])
async def test_the_readme_test_logins_work_and_reset_on_restart(http, account):
    login = {"email": account["email"], "password": TEST_LOGIN_PASSWORD}
    assert (await http.post("/api/auth/login", json=login)).status_code == 200
    await http.patch("/api/profile", json={"diet": "jain", "allergens": ["soy"], "name": "Changed"})

    await seed_test_logins()  # what a restart does
    profile = (await http.get("/api/profile")).json()
    assert {k: profile[k] for k in account} == account


def test_the_readme_lists_the_test_logins():
    readme = (ROOT / "README.md").read_text()
    assert TEST_LOGIN_PASSWORD in readme
    assert all(account["email"] in readme for account in TEST_LOGINS)


# --- limits and validation found in a security review ------------------------------


def test_the_rate_limiter_refuses_past_its_limit():
    limiter = RateLimiter(2, seconds=60)
    limiter.check("key")
    limiter.check("key")
    with pytest.raises(DomainError):
        limiter.check("key")


def test_the_rate_limiter_prunes_stale_keys():
    """Many different addresses must not grow the limiter without bound."""
    limiter = RateLimiter(1, seconds=60, max_keys=5)
    past = time.monotonic() - 120
    for i in range(5):
        limiter._hits[f"stale{i}"] = deque([past])
    limiter.check("fresh")  # passing max_keys brings the sweep
    assert set(limiter._hits) == {"fresh"}


def test_the_rate_limiter_stays_bounded_within_one_window():
    """A burst of new keys must not grow the dict while the once-a-window sweep is not due."""
    limiter = RateLimiter(1, seconds=60, max_keys=5)
    for i in range(100):
        limiter.check(f"key{i}")
    assert len(limiter._hits) <= 5


async def test_commerce_calls_are_capped_per_user(http, monkeypatch):
    """Found in review: signed-in API calls had no shared limit at all."""
    monkeypatch.setattr(commerce, "_limit", RateLimiter(2))
    headers = await _user(http)
    assert (await http.get("/api/cart", headers=headers)).status_code == 200
    assert (await http.get("/api/cart", headers=headers)).status_code == 200
    refused = await http.get("/api/cart", headers=headers)
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "RATE_LIMITED"
    other = await _user(http)  # a different account has its own allowance
    assert (await http.get("/api/cart", headers=other)).status_code == 200


async def test_login_guesses_are_capped_for_everyone_together(http, monkeypatch):
    """A new spoofed address and email for every guess must still meet one shared cap."""
    monkeypatch.setattr(auth_api, "_login_all_limit", RateLimiter(3))
    statuses = []
    for i in range(4):
        guess = {"email": f"who{i}@example.com", "password": f"guess-{i}"}
        faked = {"X-Forwarded-For": f"10.9.{i}.7"}
        statuses.append((await http.post("/api/auth/login", json=guess, headers=faked)).status_code)
    assert statuses[:3] == [401] * 3
    assert statuses[-1] == 429


async def test_event_streams_are_capped_per_account(http):
    headers = await _user(http)
    streams = []
    try:
        for _ in range(8):  # a few tabs are normal: phone, laptop, one reload
            stream = http.stream("GET", "/api/events", headers=headers)
            response = await stream.__aenter__()
            assert response.status_code == 200
            streams.append(stream)
        extra = await http.get("/api/events", headers=headers)
        assert extra.status_code == 429
        assert extra.json()["error"]["code"] == "TOO_MANY_STREAMS"
    finally:
        for stream in streams:
            await stream.__aexit__(None, None, None)
    # Closing the tabs gives their slots back, so a closed tab can never lock the account out.
    for _ in range(20):
        probe = http.stream("GET", "/api/events", headers=headers)
        response = await probe.__aenter__()
        await probe.__aexit__(None, None, None)
        if response.status_code == 200:
            break
        await asyncio.sleep(0.05)
    else:
        pytest.fail("closing streams did not release their slots")


async def test_blank_or_short_names_and_addresses_are_refused(http):
    body = signup_body(name="   ", address="  ")
    assert (await http.post("/api/auth/signup", json=body)).status_code == 422
    body = signup_body(address="  x  ")
    assert (await http.post("/api/auth/signup", json=body)).status_code == 422

    headers = await _user(http)
    assert (await http.patch("/api/profile", json={"name": "  "}, headers=headers)).status_code == 422
    assert (await http.patch("/api/profile", json={"address": "   "}, headers=headers)).status_code == 422
    reply = await http.patch("/api/profile", json={"name": "  Asha  "}, headers=headers)
    assert reply.json()["name"] == "Asha"


async def test_profile_vegan_expansion_works_on_patch_too(http):
    headers = await _user(http)
    reply = await http.patch("/api/profile", json={"diet": "vegan"}, headers=headers)
    assert reply.status_code == 200
    profile = reply.json()
    assert profile["diet"] == "veg"
    assert set(profile["allergens"]) >= {"dairy", "egg"}


async def test_going_vegan_keeps_the_saved_allergies(http):
    """Found in review: a vegan patch replaced the saved allergens instead of adding to them."""
    await http.post("/api/auth/signup", json=signup_body(allergens=["peanut"]))
    reply = await http.patch("/api/profile", json={"diet": "vegan"})
    assert reply.status_code == 200
    profile = reply.json()
    assert profile["diet"] == "veg"
    assert set(profile["allergens"]) >= {"peanut", "dairy", "egg"}


async def test_a_lone_coordinate_updates_only_that_half(http):
    """Found in review: a lone `lng` was silently ignored instead of moving the saved location."""
    headers = await _user(http)
    user_id = (await http.get("/api/profile", headers=headers)).json()["id"]
    await http.patch("/api/profile", json={"lat": 12.9352, "lng": 77.6244}, headers=headers)
    reply = await http.patch("/api/profile", json={"lng": 77.70}, headers=headers)
    assert reply.status_code == 200
    async with session_scope() as session:
        saved = await session.get_one(User, user_id)
        assert saved.lat == pytest.approx(12.9352)  # kept, because only lng was sent
        assert saved.lng == pytest.approx(77.70)


async def test_changing_only_the_city_moves_the_location_to_its_centre(http):
    headers = await _user(http)  # Bengaluru
    user_id = (await http.get("/api/profile", headers=headers)).json()["id"]
    await http.patch("/api/profile", json={"lat": 12.9352, "lng": 77.6244}, headers=headers)
    reply = await http.patch("/api/profile", json={"city": "Mumbai"}, headers=headers)
    assert reply.status_code == 200
    async with session_scope() as session:
        saved = await session.get_one(User, user_id)
        assert saved.lat == pytest.approx(19.0760)
        assert saved.lng == pytest.approx(72.8777)
