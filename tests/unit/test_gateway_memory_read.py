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

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from gateway.memory_read import MEMORY_PATH, SCHEMA, memory_read
from gateway.readmodel import STALE_AFTER_MS
from gateway.server import GatewayServer, ReadRequestHandler, ReadService
from gateway_support import joined_run, record
from minekin_core.adapters.sqlite.session_log import BELIEF_RECORDED, COMMITMENT_RECORDED
from minekin_core.application.ports.clock import FakeClock

_TIMEOUT = 10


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
    assert "csrfToken" not in document


def test_a_post_to_the_memory_route_is_refused_as_not_a_write(base_url: str) -> None:
    request = urllib.request.Request(base_url + MEMORY_PATH, data=b"{}", method="POST")

    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(request, timeout=_TIMEOUT)

    assert caught.value.code == 405
