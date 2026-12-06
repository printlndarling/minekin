"""The Dashboard's memory read: what the Kin remembers, as rows rather than a retelling.

This is the surface the memory panel mounts. It composes the two readers that
already exist — unfinished commitments and the beliefs of every account — and
adds no judgment of its own. The properties worth pinning are the ones a panel
could otherwise overstate: each packet keeps its own reading rule and status, so
an empty ledger reads as `not_retrieved` rather than as "the Kin remembers
nothing", a revision hides the row it replaced without changing the ledger, and
the path is GET only with no `csrfToken` because it has no write to guard.
"""

from __future__ import annotations

import asyncio
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from gateway import server_config
from gateway.memory_read import MEMORY_PATH, SCHEMA, memory_read
from gateway.readmodel import STALE_AFTER_MS
from gateway.server import GatewayServer, ReadRequestHandler, ReadService
from gateway_support import (
    KIN_ID,
    RUN_ID,
    SESSION_ID,
    joined_run,
    log_for,
    policy_payload,
    record,
    seed_kin,
)
from minekin_core.adapters.launcher.orphans import Liveness
from minekin_core.adapters.sqlite.session_log import (
    AUTH_POLICY_FROZEN,
    BELIEF_RECORDED,
    COMMITMENT_RECORDED,
    INPUT_LEASE_GRANTED,
    INPUT_RELEASED,
    SESSION_STATE_TRANSITIONED,
    SKILL_STEP_RECORDED,
)
from minekin_core.application.ports.clock import FakeClock
from minekin_core.cli.status import ClientSummary, LedgerSummary, ObservedState, StatusReport
from minekin_core.domain.events import EventSource, TrustClass
from minekin_core.domain.goal_spec import (
    GOAL_DIRECTION_VARIABLE,
    GOAL_PRODUCT_VARIABLE,
    GOAL_QUANTITY_VARIABLE,
    GOAL_SOURCE_ITEM_VARIABLE,
)
from minekin_core.domain.operator_config import OperatorConfig, config_path, save_operator_config

_TIMEOUT = 10


@pytest.fixture(autouse=True)
def _empty_launch_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """The anchor now follows the launch environment, so no test may inherit one."""

    for name in (
        GOAL_PRODUCT_VARIABLE,
        GOAL_QUANTITY_VARIABLE,
        GOAL_SOURCE_ITEM_VARIABLE,
        GOAL_DIRECTION_VARIABLE,
        "MINEKIN_ENV_FILE",
    ):
        monkeypatch.delenv(name, raising=False)


def _save(root: Path, *, revision: int = 0, host: str = "127.0.0.1", port: int = 25566) -> None:
    status, _document = server_config.save_from_request(
        root, body={"revision": revision, "fields": {"host": host, "port": port}}
    )
    assert status == 200


def _place_step(root: Path, *, x: int, y: int, z: int) -> None:
    record(
        root,
        SKILL_STEP_RECORDED,
        {
            "skill": "break_seen_block",
            "result": "CONFIRMED",
            "reason": "",
            "place": {"x": x, "y": y, "z": z},
        },
    )


def _transition(root: Path, *, run_id: str, session_id: str | None, to: str = "STOPPED") -> None:
    """One recorded lifecycle move, so the reader has a session row to find."""

    asyncio.run(
        log_for(root).record_session_event(
            event_type=SESSION_STATE_TRANSITIONED,
            kin_id=str(KIN_ID),
            run_id=run_id,
            session_id=session_id,
            generation=1,
            payload={"from": "PLAYABLE", "to": to},
            source=EventSource.CORE,
            trust_class=TrustClass.CORE,
        )
    )


def _goal_step(
    root: Path,
    *,
    run_id: str,
    product_id: str = "",
    goal_product_id: str = "",
    skill: str = "craft_take_result",
    result: str = "CONFIRMED",
    reason: str = "",
    survival_phase: str | None = None,
) -> None:
    """One step row the goal-history reader can anchor on, attributed to a stated run."""

    payload: dict[str, object] = {
        "skill": skill,
        "result": result,
        "reason": reason,
        "product_id": product_id,
        "goal_product_id": goal_product_id,
        "goal": "",
    }
    if survival_phase is not None:
        payload["survival_phase"] = survival_phase
    asyncio.run(
        log_for(root).record_session_event(
            event_type=SKILL_STEP_RECORDED,
            kin_id=str(KIN_ID),
            run_id=run_id,
            session_id=SESSION_ID,
            generation=1,
            payload=payload,
            source=EventSource.CORE,
            trust_class=TrustClass.CORE,
        )
    )


def _save_goal(root: Path, product_id: str) -> None:
    save_operator_config(root, OperatorConfig(goal_product_id=product_id))


def _env_file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "launch.env"
    path.write_text(body, encoding="utf-8")
    return path


def _status(*, session_id: str | None, liveness: Liveness, state: ObservedState) -> StatusReport:
    clients = (
        ()
        if session_id is None
        else (
            ClientSummary(
                session_id=session_id, generation=1, overlay="overlay", pid=4242, liveness=liveness
            ),
        )
    )
    return StatusReport(
        kin_id=str(KIN_ID),
        state=state,
        clients=clients,
        ledger=LedgerSummary(events_recorded=0, last_event_type=None, last_observed_at_utc=None),
    )


def _status_reader(
    *, session_id: str | None, liveness: Liveness, state: ObservedState
) -> Callable[..., StatusReport]:
    """A stand-in for `read_status`, typed with the keyword the read passes."""

    def read(root: Path, *, kin_selector: str | None) -> StatusReport:
        return _status(session_id=session_id, liveness=liveness, state=state)

    return read


def _packet(document: dict[str, Any], key: str) -> dict[str, Any]:
    return document[key]


def _records(packet: dict[str, Any]) -> list[dict[str, Any]]:
    return packet["records"]


def test_the_read_carries_both_kinds_of_memory_with_their_own_rules(tmp_path: Path) -> None:
    joined_run(tmp_path)
    record(
        tmp_path,
        COMMITMENT_RECORDED,
        {
            "text": "bring Alex a stack of oak planks",
            "due": "next time we meet",
            "evidence_ref": "event-chat-1",
            "observation_ref": "tick=650;generation=3",
            "supersedes_ref": "",
        },
    )
    record(
        tmp_path,
        BELIEF_RECORDED,
        {
            "subject": "key-1",
            "statement": "Alex keeps their word",
            "evidence_ref": "event-line-1",
            "observation_ref": "tick=650;generation=3",
            "supersedes_ref": "",
        },
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert document["schemaVersion"] == SCHEMA
    assert document["staleAfterMs"] == STALE_AFTER_MS
    assert "observedAt" in document
    commitments = _packet(document, "commitments")
    assert commitments["retriever_version"] == "commitments-v2"
    assert [row["text"] for row in _records(commitments)] == ["bring Alex a stack of oak planks"]
    beliefs = _packet(document, "beliefs")
    assert beliefs["retriever_version"] == "beliefs-overview-v1"
    assert [(row["subject"], row["statement"]) for row in _records(beliefs)] == [
        ("key-1", "Alex keeps their word")
    ]


def test_the_read_has_no_csrf_token_because_it_has_no_write_partner(tmp_path: Path) -> None:
    joined_run(tmp_path)

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert "csrfToken" not in document


def test_an_empty_ledger_reads_as_not_retrieved_not_as_an_empty_mind(tmp_path: Path) -> None:
    joined_run(tmp_path)

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    for key in ("commitments", "beliefs"):
        assert document[key]["status"] == "not_retrieved", key
        assert _records(document[key]) == [], key


def test_places_come_from_the_run_scoped_to_the_saved_target(tmp_path: Path) -> None:
    """The saved target names one profile; a run frozen under that name is its history.

    The target's name is derived from the endpoint, not one constant shared by
    every saved server. Without that, a coordinate from one endpoint would be
    presented as belonging to another, since the profile id is the only world
    scope the ledger has.
    """

    seed_kin(tmp_path)
    _save(tmp_path)
    profile_id = server_config.saved_profile_id(tmp_path)
    assert profile_id.startswith("dashboard-server-")
    record(tmp_path, AUTH_POLICY_FROZEN, policy_payload() | {"server_profile_id": profile_id})
    _place_step(tmp_path, x=3, y=64, z=-2)

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    places = _packet(document, "places")
    assert places["retriever_version"] == "place-history-v1"
    assert places["status"] == "found"
    assert places["freshness"] == "historical"
    assert places["current_world_applicability"] == "same_profile"
    assert places["world_identity"] == "unconfirmed"
    assert places["anchor"] == {"kind": "world_scope", "value": profile_id}
    assert [row["place"] for row in _records(places)] == [{"x": 3, "y": 64, "z": -2}]
    assert _records(places)[0]["server_profile_id"] == profile_id


def test_without_a_saved_target_the_read_carries_no_coordinates(tmp_path: Path) -> None:
    seed_kin(tmp_path)
    record(tmp_path, AUTH_POLICY_FROZEN, policy_payload())
    _place_step(tmp_path, x=3, y=64, z=-2)

    places = _packet(memory_read(tmp_path, kin_selector=None, clock=FakeClock()), "places")

    assert places["status"] == "world_unknown"
    assert places["current_world_applicability"] == "unknown"
    assert places["anchor"] == {"kind": "world_scope", "value": ""}
    assert places["records"] == []


def test_changing_the_saved_target_stops_carrying_the_old_targets_places(
    tmp_path: Path,
) -> None:
    seed_kin(tmp_path)
    _save(tmp_path)
    old_profile_id = server_config.saved_profile_id(tmp_path)
    record(tmp_path, AUTH_POLICY_FROZEN, policy_payload() | {"server_profile_id": old_profile_id})
    _place_step(tmp_path, x=3, y=64, z=-2)

    _save(tmp_path, revision=1, host="192.0.2.1")
    new_profile_id = server_config.saved_profile_id(tmp_path)
    assert new_profile_id != old_profile_id

    places = _packet(memory_read(tmp_path, kin_selector=None, clock=FakeClock()), "places")

    assert places["status"] == "not_retrieved"
    assert places["records"] == []
    assert places["records_from_other_worlds"] == 1
    assert places["anchor"] == {"kind": "world_scope", "value": new_profile_id}


def test_the_last_session_record_is_carried_with_its_release_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recovery packet's lifecycle record, not its skill experiences.

    The record is what an operator cannot get anywhere else on the dashboard:
    which phase the previous run last recorded and whether its input lease was
    released. The experiences member has its own read on the identity surface,
    so this read does not carry a second copy of it.
    """

    seed_kin(tmp_path)
    _save(tmp_path)
    profile_id = server_config.saved_profile_id(tmp_path)
    record(tmp_path, AUTH_POLICY_FROZEN, policy_payload() | {"server_profile_id": profile_id})
    _transition(tmp_path, run_id=RUN_ID, session_id=SESSION_ID)
    record(tmp_path, INPUT_LEASE_GRANTED, {"generation": 1})
    record(tmp_path, INPUT_RELEASED, {"generation": 1})
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    packet = _packet(document, "lastSession")
    assert packet["retriever_version"] == "last-session-v1"
    assert packet["status"] == "found"
    assert packet["freshness"] == "historical"
    assert "skill_experiences" not in packet
    row = packet["record"]
    assert row["run_id"] == RUN_ID
    assert row["last_recorded_phase"] == "STOPPED"
    assert row["input_release"] == "released_recorded"
    assert row["server_profile_id"] == profile_id
    assert packet["current_world_applicability"] == "same_profile"
    assert packet["world_identity"] == "unconfirmed"
    assert document["activeRunExcluded"] is False


def test_a_live_client_run_is_not_reported_as_the_last_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run an observed live client belongs to is the present, not the past.

    The reader excludes one run by id; the Gateway has to name the right one.
    It matches the live client's session id against the ledger's own session
    rows, and only when the host can prove the client is alive.
    """

    seed_kin(tmp_path)
    _transition(tmp_path, run_id="old-run", session_id="old-session", to="STOPPED")
    _transition(tmp_path, run_id=RUN_ID, session_id=SESSION_ID, to="PLAYABLE")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=SESSION_ID, liveness=Liveness.ALIVE, state=ObservedState.RUNNING),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    packet = _packet(document, "lastSession")
    assert packet["record"]["run_id"] == "old-run"
    assert document["activeRunExcluded"] is True


def test_without_a_proven_live_client_the_newest_recorded_run_is_carried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe that cannot prove liveness withholds the exclusion rather than guessing.

    Excluding the newest run on a maybe is how the read would hide the session
    whose input facts an operator most needs.
    """

    seed_kin(tmp_path)
    _transition(tmp_path, run_id="old-run", session_id="old-session", to="STOPPED")
    _transition(tmp_path, run_id=RUN_ID, session_id=SESSION_ID, to="FAILED")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=SESSION_ID, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    packet = _packet(document, "lastSession")
    assert packet["record"]["run_id"] == RUN_ID
    assert document["activeRunExcluded"] is False


def test_a_live_client_with_no_ledger_rows_excludes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A session that has not recorded a row yet cannot be the one to subtract.

    The newest recorded run is then the previous session, and hiding it would
    answer "no last session" about a session the ledger actually holds.
    """

    seed_kin(tmp_path)
    _transition(tmp_path, run_id=RUN_ID, session_id=SESSION_ID, to="STOPPED")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(
            session_id="brand-new-session", liveness=Liveness.ALIVE, state=ObservedState.RUNNING
        ),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    packet = _packet(document, "lastSession")
    assert packet["record"]["run_id"] == RUN_ID
    assert document["activeRunExcluded"] is False


def test_the_goal_history_is_carried_for_the_saved_goal_product(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What this goal was recently tried for, anchored by the product the step wrote.

    The anchor is the goal the next run would use (the saved one here), not a
    skill name or a guess from a reason. Each record says which fact linked it to
    the goal, so an old label is not read with the same weight as a step that
    made the product.
    """

    seed_kin(tmp_path)
    product = "minecraft:wooden_pickaxe"
    _save_goal(tmp_path, product)
    _goal_step(
        tmp_path,
        run_id="old-run",
        goal_product_id=product,
        skill="craft_take_result",
        result="UNKNOWN",
        reason="CRAFT_RESULT_NOT_VISIBLE",
    )
    _goal_step(
        tmp_path,
        run_id="old-run",
        product_id=product,
        skill="craft_place_recipe",
        result="CONFIRMED",
    )
    _goal_step(tmp_path, run_id="old-run", product_id="minecraft:stick")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert document["goalAnchor"] == {
        "kind": "launch_goal",
        "state": "configured",
        "productId": product,
        "source": "config",
    }
    packet = _packet(document, "goalHistory")
    assert packet["retriever_version"] == "goal-history-v1"
    assert packet["status"] == "found"
    assert packet["freshness"] == "historical"
    assert packet["current_world_applicability"] == "unknown"
    assert packet["anchor"] == {"kind": "goal_scope", "value": product}
    assert [(row["skill"], row["association"]) for row in _records(packet)] == [
        ("craft_place_recipe", "product"),
        ("craft_take_result", "goal_product"),
    ]
    newest = _records(packet)[0]
    assert newest["run_id"] == "old-run"
    assert newest["source"] == "CORE"
    assert newest["trust_class"] == "CORE"
    assert newest["product_id"] == product
    assert document["activeRunExcluded"] is False


def test_the_goal_history_carries_the_body_condition_each_step_decided_from(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The memory page and the mind read the same packet: a step's decision-time
    body condition is carried through untouched, and an older row that has none
    stays readable with null rather than a guessed phase."""

    seed_kin(tmp_path)
    product = "minecraft:wooden_pickaxe"
    _save_goal(tmp_path, product)
    _goal_step(tmp_path, run_id="old-run", product_id=product)
    _goal_step(tmp_path, run_id="old-run", product_id=product, survival_phase="hungry")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    rows = _records(_packet(document, "goalHistory"))
    assert [row["survival_phase"] for row in rows] == ["hungry", None]


def test_without_a_saved_goal_the_history_names_the_missing_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No saved goal is `not_configured`, not a search for an empty product.

    The recall itself also says `no_anchor`; the anchor member is what tells the
    page whether the operator never saved a goal or the saved document could not
    be read.
    """

    seed_kin(tmp_path)
    _goal_step(tmp_path, run_id="old-run", product_id="minecraft:wooden_pickaxe")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert document["goalAnchor"] == {
        "kind": "launch_goal",
        "state": "not_configured",
        "productId": "",
        "source": "none",
    }
    packet = _packet(document, "goalHistory")
    assert packet["status"] == "no_anchor"
    assert packet["anchor"] == {"kind": "goal_scope", "value": ""}
    assert packet["records"] == []


def test_an_unreadable_saved_goal_is_named_and_carries_no_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A broken saved document must not read as "no goal was ever set".

    The goal page already reports the parse failure; this read has to say the
    same thing in its own words rather than silently searching for nothing.
    """

    seed_kin(tmp_path)
    config_path(tmp_path).write_text("{ not json", encoding="utf-8")
    _goal_step(tmp_path, run_id="old-run", product_id="minecraft:wooden_pickaxe")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert document["goalAnchor"] == {
        "kind": "launch_goal",
        "state": "unreadable",
        "productId": "",
        "source": "none",
    }
    assert _packet(document, "goalHistory")["status"] == "no_anchor"
    assert _packet(document, "goalHistory")["records"] == []


def test_the_goal_anchor_follows_the_environment_goal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """History is searched for the goal the next run would use.

    The saved document names one product and the env file another. A run would
    work toward the environment's product, so the memory page must search for
    that one; using the saved product here would show attempts at a goal the Kin
    will not be pursuing.
    """

    seed_kin(tmp_path)
    saved_product = "minecraft:wooden_pickaxe"
    environment_product = "minecraft:crafting_table"
    _save_goal(tmp_path, saved_product)
    path = _env_file(tmp_path, f"{GOAL_PRODUCT_VARIABLE}={environment_product}\n")
    monkeypatch.setenv("MINEKIN_ENV_FILE", str(path))
    _goal_step(tmp_path, run_id="old-run", product_id=environment_product)
    _goal_step(tmp_path, run_id="old-run", product_id=saved_product)
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert document["goalAnchor"] == {
        "kind": "launch_goal",
        "state": "configured",
        "productId": environment_product,
        "source": "environment",
    }
    packet = _packet(document, "goalHistory")
    assert packet["anchor"] == {"kind": "goal_scope", "value": environment_product}
    assert [row["product_id"] for row in _records(packet)] == [environment_product]


def test_a_goal_a_launch_would_refuse_leaves_no_anchor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An invalid environment goal is `unreadable`, not "no goal was saved".

    The goal page reports the refusal in its own words. This page only needs to
    say it cannot name a product to search, and it must not fall back to the
    saved product that the rejected environment value outranks.
    """

    seed_kin(tmp_path)
    _save_goal(tmp_path, "minecraft:wooden_pickaxe")
    path = _env_file(tmp_path, f"{GOAL_PRODUCT_VARIABLE}=Not An Id\n")
    monkeypatch.setenv("MINEKIN_ENV_FILE", str(path))
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=None, liveness=Liveness.GONE, state=ObservedState.IDLE),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    assert document["goalAnchor"] == {
        "kind": "launch_goal",
        "state": "unreadable",
        "productId": "",
        "source": "none",
    }
    assert _packet(document, "goalHistory")["status"] == "no_anchor"


def test_the_active_run_is_not_counted_as_goal_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The live client's run is the present; its steps are progress, not history.

    The Gateway names the run through the same liveness match the last-session
    read uses, and hands it to the goal recall so the in-flight steps do not
    appear as past attempts. Without a proven live client nothing is excluded,
    which the shared `activeRunExcluded` flag reports.
    """

    seed_kin(tmp_path)
    product = "minecraft:wooden_pickaxe"
    _save_goal(tmp_path, product)
    _goal_step(tmp_path, run_id="old-run", product_id=product, result="FAILED")
    _goal_step(tmp_path, run_id=RUN_ID, product_id=product, result="CONFIRMED")
    monkeypatch.setattr(
        "gateway.memory_read.read_status",
        _status_reader(session_id=SESSION_ID, liveness=Liveness.ALIVE, state=ObservedState.RUNNING),
    )

    document = memory_read(tmp_path, kin_selector=None, clock=FakeClock())

    packet = _packet(document, "goalHistory")
    assert [row["run_id"] for row in _records(packet)] == ["old-run"]
    assert document["activeRunExcluded"] is True


@pytest.fixture
def base_url(tmp_path: Path) -> Iterator[str]:
    joined_run(tmp_path)
    ReadRequestHandler.service = ReadService(root=tmp_path, kin_selector=None, clock=FakeClock())
    server = GatewayServer(("127.0.0.1", 0), ReadRequestHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=_TIMEOUT)


def test_the_memory_route_serves_the_packets_over_http(base_url: str) -> None:
    with urllib.request.urlopen(base_url + MEMORY_PATH, timeout=_TIMEOUT) as response:
        status = int(response.status)
        document = json.loads(response.read().decode("utf-8"))

    assert status == 200
    assert document["schemaVersion"] == SCHEMA
    assert "commitments" in document
    assert "beliefs" in document
    assert document["places"]["status"] == "world_unknown"
    assert document["lastSession"]["status"] == "not_retrieved"
    assert document["goalAnchor"] == {
        "kind": "launch_goal",
        "state": "not_configured",
        "productId": "",
        "source": "none",
    }
    assert document["goalHistory"]["status"] == "no_anchor"
    assert document["activeRunExcluded"] is False
    assert "csrfToken" not in document


def test_a_post_to_the_memory_route_is_refused_as_not_a_write(base_url: str) -> None:
    request = urllib.request.Request(base_url + MEMORY_PATH, data=b"{}", method="POST")

    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(request, timeout=_TIMEOUT)

    assert caught.value.code == 405
