"""What a model may commit the Kin to, and what the gateway refuses to keep.

Slice B of `docs/memory-gateway-implementation-plan.md`, under the retrieval
contract's rule 7: the LLM may suggest a reflection but never becomes the
authoritative writer — the model may suggest a durable intention, and this side
holds the schema, the budgets and the evidence check that decide whether it
becomes one. The candidate travels from the answer
(`Decision.commitment`, shaped but unjudged) to `judge_commitment_candidate`,
which is the single reader of what it may contain.

A recorded commitment never mutates. Ending one is two more suggestions under
the same rule: `judge_commitment_close` accepts a close that names a commitment
the offer showed and a reference the offer also showed, and a revised candidate
carries `supersedes` to name the row it replaces. The ledger keeps every row
beside the others; the reader derives which ones are still unfinished.

Four creation refusals, each by name, because "it did not become a commitment"
is not one kind of thing:

- `COMMITMENT_SCHEMA` — not an object, a field of the wrong type, or a field
  this schema does not declare. The last is the over-authority cell of the
  matrix: a commitment is an intention, not a permission, so the vocabulary
  contains no field that could round-trip as one — and a candidate carrying an
  undeclared key is refused rather than having it quietly dropped, because the
  writer is the one place that must never guess what an extra field was for.
- `COMMITMENT_NO_EVIDENCE` — nothing cited. The contract's "记起的是带出处的
  证据" is also a write rule: an intention with no reference behind it is a
  story, and stories are not stored as commitments.
- `COMMITMENT_UNBOUNDED` — empty text, or text/due past the budget. The same
  bound the reader carries with an ellipsis; a write past it is refused at the
  door instead of stored clipped, because this is remote text becoming a
  durable row.
- `COMMITMENT_UNKNOWN_EVIDENCE` — a reference that is not one of the tokens
  the answer was actually shown. Exact matching: near-misses are misses, which
  is what makes the citation checkable rather than decorative.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Final, cast

#: The longest a commitment's own text may be, aligned with the reason bound the
#: step ledger already carries (`goal_history.MAX_REASON_CHARS`): one sentence
#: of intention, not a paragraph.
MAX_COMMITMENT_CHARS: Final[int] = 240
#: "期限" is bounded but free-shaped for the first version: data the model wrote
#: down, carried to the next session as-is and never parsed as a schedule.
MAX_COMMITMENT_DUE_CHARS: Final[int] = 64

COMMITMENT_SCHEMA: Final = "COMMITMENT_SCHEMA"
COMMITMENT_NO_EVIDENCE: Final = "COMMITMENT_NO_EVIDENCE"
COMMITMENT_UNBOUNDED: Final = "COMMITMENT_UNBOUNDED"
COMMITMENT_UNKNOWN_EVIDENCE: Final = "COMMITMENT_UNKNOWN_EVIDENCE"
#: A revision named a commitment the offer did not show. Near-misses are misses
#: for the same reason they are in the evidence check: the reference must be the
#: row's own event id, character for character.
COMMITMENT_UNKNOWN_COMMITMENT: Final = "COMMITMENT_UNKNOWN_COMMITMENT"

#: Closing is its own question with its own four refusals. It shares neither the
#: text budget (there is no text) nor the creation refusal names: a reader of the
#: ledger should be able to tell a malformed intention from a malformed close.
COMMITMENT_CLOSE_SCHEMA: Final = "COMMITMENT_CLOSE_SCHEMA"
COMMITMENT_CLOSE_NO_EVIDENCE: Final = "COMMITMENT_CLOSE_NO_EVIDENCE"
COMMITMENT_CLOSE_UNKNOWN_COMMITMENT: Final = "COMMITMENT_CLOSE_UNKNOWN_COMMITMENT"
COMMITMENT_CLOSE_UNKNOWN_EVIDENCE: Final = "COMMITMENT_CLOSE_UNKNOWN_EVIDENCE"

#: An intention ends two ways the model may name. Replacement is not here on
#: purpose: it is not a close the model declares but a fact the reader derives
#: from the newer row's `supersedes_ref`.
COMMITMENT_FULFILLED: Final = "fulfilled"
COMMITMENT_ABANDONED: Final = "abandoned"
CLOSE_OUTCOMES: Final = frozenset({COMMITMENT_FULFILLED, COMMITMENT_ABANDONED})

#: The whole vocabulary: a proposal, its optional when, what it cites, and the
#: commitment it replaces when the proposal is a revision.
_CANDIDATE_KEYS: Final[frozenset[str]] = frozenset({"text", "due", "evidence_ref", "supersedes"})
#: A close has no free text: which commitment, how it ended, and what showed it.
_CLOSE_CANDIDATE_KEYS: Final[frozenset[str]] = frozenset({"ref", "outcome", "evidence_ref"})


@dataclass(frozen=True, slots=True)
class Commitment:
    """A judged candidate: an intention this side agreed to remember.

    `due` is `""` when the answer named none — absent stays absent rather than
    becoming a fabricated deadline. `supersedes_ref` is `""` for a new intention
    and the replaced row's event id for a revision; the old row stays in the
    ledger either way.
    """

    text: str
    due: str
    evidence_ref: str
    supersedes_ref: str = ""


@dataclass(frozen=True, slots=True)
class CommitmentClose:
    """A judged close: which recorded intention ended, how, and what showed it."""

    ref: str
    outcome: str
    evidence_ref: str


def judge_commitment_candidate(
    raw: object,
    *,
    witnesses: Collection[str],
    shown_commitments: Collection[str] = (),
    text_chars: int = MAX_COMMITMENT_CHARS,
    due_chars: int = MAX_COMMITMENT_DUE_CHARS,
) -> Commitment | str:
    """One candidate in, one `Commitment` or one refusal name out.

    `witnesses` is the set of references the answer was shown in its own offer
    (the observation handle, a shown event id): a citation outside it is an
    invention, and inventing evidence is the exact failure this gate exists for.
    `shown_commitments` is the set of commitment event ids the offer carried;
    a revision may only name one of those.
    """

    if not isinstance(raw, Mapping):
        return COMMITMENT_SCHEMA
    candidate = cast("Mapping[str, Any]", raw)
    if len(candidate) > len(_CANDIDATE_KEYS):
        return COMMITMENT_SCHEMA
    if any(key not in _CANDIDATE_KEYS for key in candidate):
        return COMMITMENT_SCHEMA
    text = candidate.get("text")
    due = candidate.get("due", "")
    evidence = candidate.get("evidence_ref", "")
    supersedes = candidate.get("supersedes", "")
    if (
        not isinstance(text, str)
        or not isinstance(due, str)
        or not isinstance(evidence, str)
        or not isinstance(supersedes, str)
    ):
        return COMMITMENT_SCHEMA
    if not evidence:
        return COMMITMENT_NO_EVIDENCE
    stripped = text.strip()
    if not stripped or len(stripped) > text_chars or len(due) > due_chars:
        return COMMITMENT_UNBOUNDED
    if evidence not in witnesses:
        return COMMITMENT_UNKNOWN_EVIDENCE
    if supersedes and supersedes not in shown_commitments:
        return COMMITMENT_UNKNOWN_COMMITMENT
    return Commitment(
        text=stripped,
        due=due,
        evidence_ref=evidence,
        supersedes_ref=supersedes,
    )


def judge_commitment_close(
    raw: object,
    *,
    witnesses: Collection[str],
    shown_commitments: Collection[str],
) -> CommitmentClose | str:
    """One close in, one `CommitmentClose` or one refusal name out.

    The two references answer two different questions. `ref` says which
    intention ended, and it must be a row the offer carried. `evidence_ref`
    says what showed the ending, and it is checked against the same witnesses
    creation uses — the commitment's own event id is not evidence that it was
    kept, so it is not in that set.
    """

    if not isinstance(raw, Mapping):
        return COMMITMENT_CLOSE_SCHEMA
    candidate = cast("Mapping[str, Any]", raw)
    if len(candidate) > len(_CLOSE_CANDIDATE_KEYS):
        return COMMITMENT_CLOSE_SCHEMA
    if any(key not in _CLOSE_CANDIDATE_KEYS for key in candidate):
        return COMMITMENT_CLOSE_SCHEMA
    ref = candidate.get("ref")
    outcome = candidate.get("outcome")
    evidence = candidate.get("evidence_ref", "")
    if not isinstance(ref, str) or not isinstance(outcome, str) or not isinstance(evidence, str):
        return COMMITMENT_CLOSE_SCHEMA
    if outcome not in CLOSE_OUTCOMES:
        return COMMITMENT_CLOSE_SCHEMA
    if not ref or ref not in shown_commitments:
        return COMMITMENT_CLOSE_UNKNOWN_COMMITMENT
    if not evidence:
        return COMMITMENT_CLOSE_NO_EVIDENCE
    if evidence not in witnesses:
        return COMMITMENT_CLOSE_UNKNOWN_EVIDENCE
    return CommitmentClose(ref=ref, outcome=outcome, evidence_ref=evidence)
