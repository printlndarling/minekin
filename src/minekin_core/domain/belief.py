"""What a model may conclude about a person, and what the gateway refuses to keep.

Slice C of `docs/memory-gateway-implementation-plan.md`, under the retrieval
contract's rule 7: the model may suggest a reflection but never becomes the
authoritative writer. A belief is the Kin's own earlier conclusion about one
account, recorded with the chat line it was drawn from; it is not player
testimony, not a world fact and not permission. The candidate travels from the
answer (`Decision.belief`, shaped but unjudged) to `judge_belief_candidate`,
which is the single reader of what it may contain.

Five refusals, each by name, because "it did not become a belief" is not one
kind of thing:

- `BELIEF_SCHEMA` — not an object, a field of the wrong type, or a field this
  schema does not declare. The last is the over-authority cell of the matrix: a
  belief is a conclusion, not a permission, so the vocabulary contains no field
  that could round-trip as one. An undeclared key is refused rather than quietly
  dropped, because the writer is the one place that must never guess what an
  extra field was for.
- `BELIEF_NO_EVIDENCE` — nothing cited. A conclusion about a person with no line
  behind it is a story, and stories are not stored as memories.
- `BELIEF_UNBOUNDED` — an empty subject, or a statement past the budget. The same
  bound the reader carries with an ellipsis; a write past it is refused at the
  door instead of stored clipped, because this is remote text becoming a durable
  row.
- `BELIEF_UNKNOWN_SUBJECT` — the conclusion is about an account the offer did
  not show among the people speaking. Near-misses are misses: the subject must
  be the account key, character for character.
- `BELIEF_UNKNOWN_EVIDENCE` — the citation is not a chat line the offer showed
  for that same account. A line someone else said is not evidence about this
  person, and inventing evidence is the exact failure this gate exists for.
- `BELIEF_UNKNOWN_BELIEF` — a revision names a belief the offer did not show for
  that account. A belief about one person cannot replace a belief about another.

A recorded belief never mutates. A revision is another suggestion carrying
`supersedes`, and the old row stays in the ledger beside the new one.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Final, cast

#: The longest account key a conclusion may name. Aligned with the chat reader's
#: own sender-key bound: a key past it was never carried, so it cannot be a
#: subject this side showed.
MAX_BELIEF_SUBJECT_CHARS: Final[int] = 64
#: The longest a belief's own text may be, aligned with the commitment bound:
#: one sentence of conclusion, not a paragraph.
MAX_BELIEF_STATEMENT_CHARS: Final[int] = 240

BELIEF_SCHEMA: Final = "BELIEF_SCHEMA"
BELIEF_NO_EVIDENCE: Final = "BELIEF_NO_EVIDENCE"
BELIEF_UNBOUNDED: Final = "BELIEF_UNBOUNDED"
BELIEF_UNKNOWN_SUBJECT: Final = "BELIEF_UNKNOWN_SUBJECT"
BELIEF_UNKNOWN_EVIDENCE: Final = "BELIEF_UNKNOWN_EVIDENCE"
BELIEF_UNKNOWN_BELIEF: Final = "BELIEF_UNKNOWN_BELIEF"

#: The whole vocabulary: who it is about, what the Kin concluded, the line it was
#: drawn from, and the belief it replaces when the proposal is a revision.
_CANDIDATE_KEYS: Final[frozenset[str]] = frozenset(
    {"subject", "statement", "evidence_ref", "supersedes"}
)


@dataclass(frozen=True, slots=True)
class Belief:
    """A judged candidate: a conclusion this side agreed to remember.

    `supersedes_ref` is `""` for a first conclusion and the replaced row's event
    id for a revision; the old row stays in the ledger either way.
    """

    subject: str
    statement: str
    evidence_ref: str
    supersedes_ref: str = ""


def judge_belief_candidate(
    raw: object,
    *,
    shown_actor_lines: Mapping[str, str],
    shown_beliefs: Mapping[str, Collection[str]],
    statement_chars: int = MAX_BELIEF_STATEMENT_CHARS,
) -> Belief | str:
    """One candidate in, one `Belief` or one refusal name out.

    `shown_actor_lines` maps each chat-line event id the offer showed to the
    account that said it. `shown_beliefs` maps each account key the offer showed
    to the belief event ids it carried for that account. A citation outside
    either set was never shown, which is the whole of what the two evidence
    refusals mean.
    """

    if not isinstance(raw, Mapping):
        return BELIEF_SCHEMA
    candidate = cast("Mapping[str, Any]", raw)
    if len(candidate) > len(_CANDIDATE_KEYS):
        return BELIEF_SCHEMA
    if any(key not in _CANDIDATE_KEYS for key in candidate):
        return BELIEF_SCHEMA
    subject = candidate.get("subject")
    statement = candidate.get("statement")
    evidence = candidate.get("evidence_ref", "")
    supersedes = candidate.get("supersedes", "")
    if (
        not isinstance(subject, str)
        or not isinstance(statement, str)
        or not isinstance(evidence, str)
        or not isinstance(supersedes, str)
    ):
        return BELIEF_SCHEMA
    if not evidence:
        return BELIEF_NO_EVIDENCE
    stripped = statement.strip()
    if (
        not subject
        or len(subject) > MAX_BELIEF_SUBJECT_CHARS
        or not stripped
        or len(stripped) > statement_chars
    ):
        return BELIEF_UNBOUNDED
    if subject not in set(shown_actor_lines.values()):
        return BELIEF_UNKNOWN_SUBJECT
    if evidence not in shown_actor_lines or shown_actor_lines[evidence] != subject:
        return BELIEF_UNKNOWN_EVIDENCE
    if supersedes and supersedes not in shown_beliefs.get(subject, ()):
        return BELIEF_UNKNOWN_BELIEF
    return Belief(
        subject=subject,
        statement=stripped,
        evidence_ref=evidence,
        supersedes_ref=supersedes,
    )
