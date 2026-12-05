"""What a model may conclude about a person, and what the gateway refuses to keep.

Slice C's person half, under the retrieval contract's rule 7: the model may suggest
what it now thinks of an account, and this side holds the schema, the bounds and the
evidence check that decide whether it becomes a row. A belief must name one of the
speakers the offer actually showed, and cite one of that speaker's own lines from
the same offer: a conclusion about someone who was not there, or supported by a line
that person never said, is a story rather than a memory.

A recorded belief never mutates. A revision is another suggestion carrying
`supersedes`, naming a belief the offer showed for the same account; the old row
stays in the ledger beside the new one.
"""

from __future__ import annotations

import pytest

from minekin_core.domain.belief import (
    BELIEF_NO_EVIDENCE,
    BELIEF_SCHEMA,
    BELIEF_UNBOUNDED,
    BELIEF_UNKNOWN_BELIEF,
    BELIEF_UNKNOWN_EVIDENCE,
    BELIEF_UNKNOWN_SUBJECT,
    MAX_BELIEF_STATEMENT_CHARS,
    MAX_BELIEF_SUBJECT_CHARS,
    Belief,
    judge_belief_candidate,
)

#: The chat lines the offer showed, keyed by event id, with the account that said
#: each one. Two lines belong to key-1 and one to key-2.
LINES = {
    "event-line-1": "key-1",
    "event-line-2": "key-1",
    "event-line-3": "key-2",
}
#: The beliefs the offer showed, keyed by the account they are about.
BELIEFS: dict[str, tuple[str, ...]] = {
    "key-1": ("event-belief-1",),
    "key-2": ("event-belief-2",),
}


def judged(candidate: object) -> Belief | str:
    return judge_belief_candidate(candidate, shown_actor_lines=LINES, shown_beliefs=BELIEFS)


def test_a_supported_conclusion_about_a_shown_speaker_is_accepted() -> None:
    assert judged(
        {
            "subject": "key-1",
            "statement": "  Alex keeps their word  ",
            "evidence_ref": "event-line-1",
        }
    ) == Belief(
        subject="key-1",
        statement="Alex keeps their word",
        evidence_ref="event-line-1",
        supersedes_ref="",
    )


def test_a_revision_names_a_belief_the_offer_showed_for_the_same_account() -> None:
    assert judged(
        {
            "subject": "key-1",
            "statement": "Alex keeps their word unless it costs them",
            "evidence_ref": "event-line-2",
            "supersedes": "event-belief-1",
        }
    ) == Belief(
        subject="key-1",
        statement="Alex keeps their word unless it costs them",
        evidence_ref="event-line-2",
        supersedes_ref="event-belief-1",
    )


@pytest.mark.parametrize(
    "candidate",
    [
        ["not", "an", "object"],
        {
            "subject": "key-1",
            "statement": "fine",
            "evidence_ref": "event-line-1",
            "permission": "move",
        },
        {"subject": 7, "statement": "fine", "evidence_ref": "event-line-1"},
        {"subject": "key-1", "statement": 7, "evidence_ref": "event-line-1"},
        {"subject": "key-1", "statement": "fine", "evidence_ref": 7},
        {"subject": "key-1", "statement": "fine", "evidence_ref": "event-line-1", "supersedes": 7},
    ],
)
def test_a_field_of_the_wrong_shape_or_a_field_the_schema_does_not_declare_is_refused(
    candidate: object,
) -> None:
    assert judged(candidate) == BELIEF_SCHEMA


def test_a_conclusion_with_no_evidence_is_refused() -> None:
    assert (
        judged({"subject": "key-1", "statement": "Alex keeps their word", "evidence_ref": ""})
        == BELIEF_NO_EVIDENCE
    )


@pytest.mark.parametrize(
    "candidate",
    [
        {"subject": "", "statement": "fine", "evidence_ref": "event-line-1"},
        {
            "subject": "s" * (MAX_BELIEF_SUBJECT_CHARS + 1),
            "statement": "fine",
            "evidence_ref": "event-line-1",
        },
        {"subject": "key-1", "statement": "   ", "evidence_ref": "event-line-1"},
        {
            "subject": "key-1",
            "statement": "s" * (MAX_BELIEF_STATEMENT_CHARS + 1),
            "evidence_ref": "event-line-1",
        },
    ],
)
def test_an_empty_or_overlong_subject_or_statement_is_refused(candidate: object) -> None:
    assert judged(candidate) == BELIEF_UNBOUNDED


def test_a_conclusion_about_someone_the_offer_did_not_show_is_refused() -> None:
    assert (
        judged(
            {
                "subject": "key-9",
                "statement": "Alex keeps their word",
                "evidence_ref": "event-line-1",
            }
        )
        == BELIEF_UNKNOWN_SUBJECT
    )


@pytest.mark.parametrize(
    "evidence",
    [
        # A line the offer never showed.
        "event-line-9",
        # A line the offer showed, but another account said it.
        "event-line-3",
    ],
)
def test_evidence_must_be_a_line_the_named_account_said_in_this_offer(evidence: str) -> None:
    assert (
        judged(
            {
                "subject": "key-1",
                "statement": "Alex keeps their word",
                "evidence_ref": evidence,
            }
        )
        == BELIEF_UNKNOWN_EVIDENCE
    )


@pytest.mark.parametrize(
    "supersedes",
    [
        # Never shown at all.
        "event-belief-9",
        # Shown, but about another account: a belief about Bo cannot replace one about Alex.
        "event-belief-2",
    ],
)
def test_a_revision_must_name_a_belief_shown_for_that_same_account(supersedes: str) -> None:
    assert (
        judged(
            {
                "subject": "key-1",
                "statement": "Alex keeps their word",
                "evidence_ref": "event-line-1",
                "supersedes": supersedes,
            }
        )
        == BELIEF_UNKNOWN_BELIEF
    )


def test_an_account_with_no_recorded_belief_may_still_earn_its_first_one() -> None:
    """The map is what was shown, not what exists: an empty entry means no belief was
    shown for that account yet, and a first conclusion is exactly what may follow."""

    assert judge_belief_candidate(
        {"subject": "key-3", "statement": "Bo listens", "evidence_ref": "event-line-4"},
        shown_actor_lines={"event-line-4": "key-3"},
        shown_beliefs={"key-3": ()},
    ) == Belief(
        subject="key-3",
        statement="Bo listens",
        evidence_ref="event-line-4",
        supersedes_ref="",
    )
