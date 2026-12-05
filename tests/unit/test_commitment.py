"""A model-suggested commitment is judged against the contract, never stored on its word.

Slice B of the memory plan (`docs/memory-gateway-implementation-plan.md`): the
only writer of a commitment is a candidate the model suggested, and the gateway
accepts it only when it is well-shaped, bounded, and cites a reference the Kin
was actually shown. The matrix below is that sentence, one refusal per cell.
"""

from __future__ import annotations

from minekin_core.domain.commitment import (
    COMMITMENT_ABANDONED,
    COMMITMENT_CLOSE_NO_EVIDENCE,
    COMMITMENT_CLOSE_SCHEMA,
    COMMITMENT_CLOSE_UNKNOWN_COMMITMENT,
    COMMITMENT_CLOSE_UNKNOWN_EVIDENCE,
    COMMITMENT_FULFILLED,
    COMMITMENT_NO_EVIDENCE,
    COMMITMENT_SCHEMA,
    COMMITMENT_UNBOUNDED,
    COMMITMENT_UNKNOWN_COMMITMENT,
    COMMITMENT_UNKNOWN_EVIDENCE,
    MAX_COMMITMENT_CHARS,
    MAX_COMMITMENT_DUE_CHARS,
    Commitment,
    CommitmentClose,
    judge_commitment_candidate,
    judge_commitment_close,
)

SHOWN = "tick=650;generation=3"
COMMITMENT_EVENT = "event-commitment-1"


def close_candidate(**overrides: object) -> dict[str, object]:
    candidate: dict[str, object] = {
        "ref": COMMITMENT_EVENT,
        "outcome": COMMITMENT_FULFILLED,
        "evidence_ref": SHOWN,
    }
    candidate.update(overrides)
    return candidate


def test_a_complete_candidate_citing_a_shown_reference_is_accepted() -> None:
    judged = judge_commitment_candidate(
        {
            "text": "  come back to this cave before nightfall  ",
            "due": "before the next night",
            "evidence_ref": SHOWN,
        },
        witnesses=frozenset({SHOWN}),
    )

    assert judged == Commitment(
        text="come back to this cave before nightfall",
        due="before the next night",
        evidence_ref=SHOWN,
    )


def test_due_is_optional_and_reads_as_absent_not_empty_meaning() -> None:
    judged = judge_commitment_candidate(
        {"text": "keep the axe in the hotbar", "evidence_ref": SHOWN},
        witnesses=frozenset({SHOWN}),
    )

    assert isinstance(judged, Commitment)
    assert judged.due == ""


def test_a_candidate_without_evidence_is_refused_by_name() -> None:
    for raw in (
        {"text": "remember this"},
        {"text": "remember this", "evidence_ref": ""},
    ):
        assert (
            judge_commitment_candidate(raw, witnesses=frozenset({SHOWN})) == COMMITMENT_NO_EVIDENCE
        )


def test_evidence_that_was_never_shown_is_refused_by_name() -> None:
    # A near-miss is a miss: the reference must be one of the tokens the answer
    # was shown, character for character.
    for evidence in ("tick=999;generation=9", "tick=650;generation=4", SHOWN + " "):
        assert (
            judge_commitment_candidate(
                {"text": "remember this", "evidence_ref": evidence},
                witnesses=frozenset({SHOWN}),
            )
            == COMMITMENT_UNKNOWN_EVIDENCE
        )


def test_unknown_fields_are_refused_not_ignored() -> None:
    # The schema has no authority-bearing field, so a candidate that carries
    # one is trying to smuggle vocabulary this side would never honour.
    for raw in (
        {"text": "remember this", "evidence_ref": SHOWN, "permissions": ["move"]},
        {"text": "remember this", "evidence_ref": SHOWN, "text2": "x"},
    ):
        assert judge_commitment_candidate(raw, witnesses=frozenset({SHOWN})) == COMMITMENT_SCHEMA


def test_a_candidate_that_is_not_an_object_is_refused_by_name() -> None:
    for raw in ("remember this", 12, ["remember this"], True):
        assert judge_commitment_candidate(raw, witnesses=frozenset({SHOWN})) == COMMITMENT_SCHEMA


def test_fields_of_the_wrong_type_are_refused_by_name() -> None:
    for raw in (
        {"text": 12, "evidence_ref": SHOWN},
        {"text": "remember this", "due": 3, "evidence_ref": SHOWN},
        {"text": "remember this", "evidence_ref": ["tick=1"]},
    ):
        assert judge_commitment_candidate(raw, witnesses=frozenset({SHOWN})) == COMMITMENT_SCHEMA


def test_the_budgets_bind_and_name_themselves() -> None:
    assert (
        judge_commitment_candidate(
            {"text": "x" * (MAX_COMMITMENT_CHARS + 1), "evidence_ref": SHOWN},
            witnesses=frozenset({SHOWN}),
        )
        == COMMITMENT_UNBOUNDED
    )
    assert (
        judge_commitment_candidate(
            {"text": "   ", "evidence_ref": SHOWN},
            witnesses=frozenset({SHOWN}),
        )
        == COMMITMENT_UNBOUNDED
    )
    assert (
        judge_commitment_candidate(
            {
                "text": "remember this",
                "due": "y" * (MAX_COMMITMENT_DUE_CHARS + 1),
                "evidence_ref": SHOWN,
            },
            witnesses=frozenset({SHOWN}),
        )
        == COMMITMENT_UNBOUNDED
    )


def test_a_commitment_may_replace_one_the_offer_showed() -> None:
    judged = judge_commitment_candidate(
        {
            "text": "return to the cave at dawn",
            "evidence_ref": SHOWN,
            "supersedes": COMMITMENT_EVENT,
        },
        witnesses=frozenset({SHOWN}),
        shown_commitments=frozenset({COMMITMENT_EVENT}),
    )

    assert judged == Commitment(
        text="return to the cave at dawn",
        due="",
        evidence_ref=SHOWN,
        supersedes_ref=COMMITMENT_EVENT,
    )


def test_a_revision_of_a_commitment_the_offer_never_showed_is_refused_by_name() -> None:
    for supersedes in ("event-other", COMMITMENT_EVENT + " "):
        assert (
            judge_commitment_candidate(
                {"text": "return at dawn", "evidence_ref": SHOWN, "supersedes": supersedes},
                witnesses=frozenset({SHOWN}),
                shown_commitments=frozenset({COMMITMENT_EVENT}),
            )
            == COMMITMENT_UNKNOWN_COMMITMENT
        )


def test_a_revision_reference_of_the_wrong_type_is_refused_as_schema() -> None:
    assert (
        judge_commitment_candidate(
            {"text": "return at dawn", "evidence_ref": SHOWN, "supersedes": 7},
            witnesses=frozenset({SHOWN}),
            shown_commitments=frozenset({COMMITMENT_EVENT}),
        )
        == COMMITMENT_SCHEMA
    )


def test_a_close_names_a_shown_commitment_and_a_shown_reference() -> None:
    judged = judge_commitment_close(
        close_candidate(outcome=COMMITMENT_ABANDONED),
        witnesses=frozenset({SHOWN}),
        shown_commitments=frozenset({COMMITMENT_EVENT}),
    )

    assert judged == CommitmentClose(
        ref=COMMITMENT_EVENT,
        outcome=COMMITMENT_ABANDONED,
        evidence_ref=SHOWN,
    )


def test_a_close_of_a_commitment_the_offer_never_showed_is_refused_by_name() -> None:
    for ref in ("event-other", "", COMMITMENT_EVENT + " "):
        assert (
            judge_commitment_close(
                close_candidate(ref=ref),
                witnesses=frozenset({SHOWN}),
                shown_commitments=frozenset({COMMITMENT_EVENT}),
            )
            == COMMITMENT_CLOSE_UNKNOWN_COMMITMENT
        )


def test_a_close_needs_evidence_and_evidence_the_offer_showed() -> None:
    for evidence, expected in (
        ("", COMMITMENT_CLOSE_NO_EVIDENCE),
        ("tick=999;generation=9", COMMITMENT_CLOSE_UNKNOWN_EVIDENCE),
    ):
        assert (
            judge_commitment_close(
                close_candidate(evidence_ref=evidence),
                witnesses=frozenset({SHOWN}),
                shown_commitments=frozenset({COMMITMENT_EVENT}),
            )
            == expected
        )


def test_a_close_outside_its_schema_is_refused_by_name() -> None:
    for raw in (
        "close it",
        12,
        close_candidate(outcome="done"),
        close_candidate(outcome="superseded"),
        close_candidate(permissions=["move"]),
        close_candidate(ref=7),
        close_candidate(evidence_ref=["tick=1"]),
    ):
        assert (
            judge_commitment_close(
                raw,
                witnesses=frozenset({SHOWN}),
                shown_commitments=frozenset({COMMITMENT_EVENT}),
            )
            == COMMITMENT_CLOSE_SCHEMA
        )
