"""The belief judging site's verdict: which event, which payload, which trust label.

`_belief_verdict` is the single place a carried belief becomes a ledger row, so its
cells pin the whole outcome matrix without a live session: an accepted conclusion
cites the line it was drawn from, a refusal names itself with bounded diagnostics
and no text, and both outcomes stay `MODEL_SUGGESTED` because the words were remote
text even when this side accepted them.
"""

from __future__ import annotations

from typing import cast

from minekin_core.adapters.sqlite.session_log import BELIEF_RECORDED, BELIEF_REJECTED
from minekin_core.cli.session import _belief_verdict  # pyright: ignore[reportPrivateUsage]
from minekin_core.domain.belief import BELIEF_SCHEMA
from minekin_core.domain.events import TrustClass

OBSERVATION = "tick=650;generation=3"
LINES = {"event-line-1": "key-1", "event-line-2": "key-2"}
BELIEFS: dict[str, tuple[str, ...]] = {"key-1": ("event-belief-1",)}


def test_an_accepted_belief_becomes_a_recorded_row_with_its_citation() -> None:
    event_type, payload, trust = _belief_verdict(
        {
            "subject": "key-1",
            "statement": "  Alex keeps their word  ",
            "evidence_ref": "event-line-1",
        },
        observation_ref=OBSERVATION,
        shown_actor_lines=LINES,
        shown_beliefs=BELIEFS,
    )

    assert event_type == BELIEF_RECORDED
    assert payload == {
        "subject": "key-1",
        "statement": "Alex keeps their word",
        "evidence_ref": "event-line-1",
        "observation_ref": OBSERVATION,
        "supersedes_ref": "",
    }
    assert trust is TrustClass.MODEL_SUGGESTED


def test_a_revision_records_the_belief_it_replaces() -> None:
    event_type, payload, _ = _belief_verdict(
        {
            "subject": "key-1",
            "statement": "Alex keeps their word unless it costs them",
            "evidence_ref": "event-line-1",
            "supersedes": "event-belief-1",
        },
        observation_ref=OBSERVATION,
        shown_actor_lines=LINES,
        shown_beliefs=BELIEFS,
    )

    assert event_type == BELIEF_RECORDED
    assert payload["supersedes_ref"] == "event-belief-1"


def test_a_refusal_names_itself_and_echoes_no_text() -> None:
    event_type, payload, trust = _belief_verdict(
        {
            "subject": "key-1",
            "statement": "Alex keeps their word",
            "evidence_ref": "event-line-1",
            "permissions": ["move"],
        },
        observation_ref=OBSERVATION,
        shown_actor_lines=LINES,
        shown_beliefs=BELIEFS,
    )

    assert event_type == BELIEF_REJECTED
    assert payload["reason_code"] == BELIEF_SCHEMA
    assert payload["statement_chars"] == len("Alex keeps their word")
    assert payload["subject_chars"] == len("key-1")
    assert payload["evidence_ref"] == "event-line-1"
    assert payload["keys"] == ["evidence_ref", "permissions", "statement", "subject"]
    assert "Alex keeps" not in str(payload)
    assert trust is TrustClass.MODEL_SUGGESTED


def test_field_names_in_diagnostics_are_sanitised_and_bounded() -> None:
    hostile: dict[str, object] = {"bad key\nwith breaks": "v"}
    hostile.update({f"k{index}": "v" for index in range(1, 11)})

    _, payload, _ = _belief_verdict(
        hostile,
        observation_ref=OBSERVATION,
        shown_actor_lines=LINES,
        shown_beliefs=BELIEFS,
    )

    keys = cast("list[str]", payload["keys"])
    assert len(keys) <= 8
    assert "badkeywithbreaks" in keys
    assert all(" " not in key and "\n" not in key for key in keys)
