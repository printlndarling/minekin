"""Recording session lifecycle events in the append-only ledger.

The contract's rule is that an adapter appends success or failure once it has a
result, not before it acts. A launch that leaves no ledger entry is a launch
nothing can be reconciled against afterwards, and a failure that leaves none is
one nobody can explain.

The ledger owns the only write connection, so each record opens the writer,
appends, and closes it. That is a whole thread per event, which is the right
trade for a command that runs twice per launch.

`SQLiteWriter` starts its thread when it is *constructed*, so the bracket here is
`try:` immediately after the constructor with `await writer.start()` inside it.
Starting the writer outside the `try` left the thread behind whenever `start()`
raised or the caller was cancelled on that await, and a non-daemon thread with
nothing left to stop it hangs the interpreter at exit. That was not hypothetical:
it is what a join report arriving as the client exits did, because a report is
written from a task that the session cancels on its way out.

Reconciling a previous run's leftovers is the same shape and lives here for the
same reason: one writer lifetime, and no second writer racing an append.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from minekin_core.adapters.sqlite.event_store import SQLiteEventStore
from minekin_core.adapters.sqlite.writer import SQLiteWriter
from minekin_core.application.ports.clock import Clock
from minekin_core.application.ports.event_store import EventEnvelope, OutboxItem, payload_digest
from minekin_core.application.recovery_service import (
    RecoveryReport,
    reconcile_pending_outbox,
)
from minekin_core.domain.errors import MinekinError
from minekin_core.domain.events import EventSource, TrustClass
from minekin_core.domain.ids import CorrelationId, EventId
from minekin_core.domain.recovery import RecoveryAction, recovery_action

PROCESS_STARTED = "SessionProcessStarted"
PROCESS_FAILED = "SessionProcessFailed"
AUTH_POLICY_FROZEN = "AuthPolicyFrozen"

# The facts a supervised session produces, by the names §5 of the internal
# architecture gives them. Closed set: a typo in an event name is otherwise
# invisible until someone queries for an event type that is never written.
HELLO_ACCEPTED = "BridgeHelloAccepted"
JOIN_OBSERVED = "JoinObserved"
PLAYABLE_ESTABLISHED = "PlayableEstablished"
INPUT_LEASE_GRANTED = "InputLeaseGranted"
INPUT_RELEASED = "InputReleased"
#: Core asked to drive the client and was told no, with the arbiter's reasons.
#: Its own event rather than one more string on the run document, because a run
#: may ask more than once — at the join and again once the world is real — and a
#: single field would keep only the last answer.
INPUT_REFUSED = "InputRefused"
SESSION_INTERRUPTED = "SessionInterrupted"
#: Which resource-pack policy the connection of one generation was actually created
#: with, as the Bridge read it off the record it handed to the client. Its own event
#: rather than a field on the run document, because the document keeps one answer per
#: name and this is a fact per attempt: every value a run reported is a row, so a
#: reader can see two of them rather than being shown only the last.
RESOURCE_PACK_POLICY_APPLIED = "ResourcePackPolicyApplied"
CLIENT_EXITED = "ClientProcessExited"
SESSION_STATE_TRANSITIONED = "SessionStateTransitioned"
#: What Core concluded when it compared the identity the Launcher encoded into argv
#: with the Session the Bridge reported. It is Core's own conclusion, in the same
#: sense `BridgeHelloAccepted` is: the Bridge is still the only side that reads the
#: live Session, so this row cannot see through a report that lies about itself —
#: what it can never be is an inference from the launch arguments, because no argv
#: text and no credential value reaches it.
SESSION_IDENTITY_COMPARED = "SessionIdentityCompared"
#: One world-skill step, as the readings concluded it: what was asked, whether the world
#: confirmed it, and the reason it did not. Its own event rather than a run-document field
#  because a run answers this question once per step and the document is written once at the
#: end — a reader watching a long autonomous run needs the step that is happening now, and
#: needs to see a FAILED three steps back rather than only the reason the run stopped.
SKILL_STEP_RECORDED = "SkillStepRecorded"
#: The word that ended an autonomous run, as the mind itself produced it. The run document has
#: this answer and the step rows do not: a halt is not a step, so a reader of the ledger alone
#: would see the last step's failure reason and `SessionInterrupted` and conclude the channel
#: went, when the readings say the mind excluded a skill and stopped by name.
AUTONOMOUS_RUN_HALTED = "AutonomousRunHalted"
PLAYER_STATE_OBSERVED = "PlayerStateObserved"
#: One commitment candidate the judging site accepted: an intention the Kin keeps, with
#: the reference it cited. Its own event rather than a table, and a revision is another
#: row of this same type naming what it replaced (`supersedes_ref`), so history is never
#: rewritten to make a list shorter.
COMMITMENT_RECORDED = "CommitmentRecorded"
#: One accepted close, naming the recorded row it ends and the reading that showed it.
#: The reader subtracts these from the unfinished list; the recorded row stays where it was.
COMMITMENT_CLOSED = "CommitmentClosed"
#: The same candidate refused, by name, with bounded diagnostics and no raw text: a
#: refusal is worth a row for the same reason a stop is — the reader of a run that
#: promised itself nothing should see whether nothing was proposed or everything was.
COMMITMENT_REJECTED = "CommitmentRejected"
#: One conclusion about one account the judging site accepted: the Kin's own
#: belief, the chat line it was drawn from and the reading under which it was
#: recorded. A revision is another row of this same type naming what it replaced
#: (`supersedes_ref`), so history is never rewritten; the reader subtracts
#: replaced rows and keeps the old one where it was.
BELIEF_RECORDED = "BeliefRecorded"
#: The same candidate refused, by name, with bounded diagnostics and no raw text:
#: a reader of a run that concluded nothing new should see whether nothing was
#: proposed or everything was refused.
BELIEF_REJECTED = "BeliefRejected"
#: Player chat the client heard, one row per line, carrying its sender: another
#: account's words with attribution, recorded because the memory contract's episode
#: layer is exactly this (亲历、玩家陈述) and because trust must survive every later
#: summary. Server/system text never reaches this row — the wire surface excludes it.
PLAYER_CHAT_OBSERVED = "PlayerChatObserved"
#: The count of heard chat lines a drain could not carry (Bridge-side ring
#: overflow). Its own row so an omission is stated rather than implied — a reader
#: of the ledger sees the gap, not a shorter conversation.
PLAYER_CHAT_OMITTED = "PlayerChatOmitted"
#: One line the Kin said, recorded when the client accepted it for sending —
#: speech's only confirmation, because the world gives no acknowledgement of it.
#: The words live here and nowhere else in the product's own files: the Bridge
#: deliberately does not log a sent line's content, and Core writes this row only
#: for an accepted send, never for a refused one (a refusal is a step row's
#: business, and it means the world never heard anything).
KIN_SAID = "KinSaid"
#: One fresh entry from the client's own last-damage record: who the game showed
#: as having hurt the Kin, or the honest damage kind when it was no entity at
#: all. The observation of WHO was near the hit — never a verdict about intent;
#: the row carries the reading and its tick, and every intent question is a
#: later judgement over it.
HURT_OBSERVED = "HurtObserved"
#: The operator's pause and resume, recorded where the session can read them back. A pause
#: is a control fact, not a session state: the frozen state machine has no PAUSED, the
#: client keeps running, and these rows say what stopped the actions and where the stop
#: landed. The pause row names the boundary it took effect at, the steps already done, the
#: skill a discarded decision was for, the authorisation it released and the time that
#: authorisation had left; the resume row names the new authorisation.
SESSION_PAUSED = "SessionPaused"
SESSION_RESUMED = "SessionResumed"

SESSION_EVENT_TYPES = frozenset(
    {
        PROCESS_STARTED,
        PROCESS_FAILED,
        AUTH_POLICY_FROZEN,
        HELLO_ACCEPTED,
        JOIN_OBSERVED,
        PLAYABLE_ESTABLISHED,
        INPUT_LEASE_GRANTED,
        INPUT_RELEASED,
        INPUT_REFUSED,
        SESSION_INTERRUPTED,
        RESOURCE_PACK_POLICY_APPLIED,
        CLIENT_EXITED,
        SESSION_STATE_TRANSITIONED,
        SESSION_IDENTITY_COMPARED,
        SKILL_STEP_RECORDED,
        AUTONOMOUS_RUN_HALTED,
        PLAYER_STATE_OBSERVED,
        COMMITMENT_RECORDED,
        COMMITMENT_CLOSED,
        COMMITMENT_REJECTED,
        BELIEF_RECORDED,
        BELIEF_REJECTED,
        PLAYER_CHAT_OBSERVED,
        PLAYER_CHAT_OMITTED,
        KIN_SAID,
        HURT_OBSERVED,
        SESSION_PAUSED,
        SESSION_RESUMED,
    }
)

SESSION_EVENT_SCHEMA_VERSION = 1


class SessionEventLog:
    """Appends the events a session produces, one writer lifetime per event.

    Two entry points per event, because there are two callers with different
    shapes: the synchronous CLI path, and a supervised session that is already
    inside an event loop and cannot nest `asyncio.run` inside it. The sync
    method is the thin one; it exists so a command that is not running a loop
    does not have to start one to write a line.
    """

    def __init__(self, database: Path, *, clock: Clock) -> None:
        self._database = database
        self._clock = clock

    def record_process_started(
        self,
        *,
        kin_id: str,
        run_id: str,
        session_id: str,
        generation: int,
        client_instance_id: str,
        argv_digest: str,
    ) -> EventEnvelope:
        return asyncio.run(
            self.record_process_started_async(
                kin_id=kin_id,
                run_id=run_id,
                session_id=session_id,
                generation=generation,
                client_instance_id=client_instance_id,
                argv_digest=argv_digest,
            )
        )

    async def record_process_started_async(
        self,
        *,
        kin_id: str,
        run_id: str,
        session_id: str,
        generation: int,
        client_instance_id: str,
        argv_digest: str,
    ) -> EventEnvelope:
        return await self._record_async(
            event_type=PROCESS_STARTED,
            kin_id=kin_id,
            run_id=run_id,
            session_id=session_id,
            generation=generation,
            client_instance_id=client_instance_id,
            payload={
                "session_id": session_id,
                "generation": generation,
                "client_instance_id": client_instance_id,
                "argv_digest": argv_digest,
            },
        )

    def record_process_failed(
        self,
        *,
        kin_id: str,
        run_id: str,
        session_id: str | None,
        generation: int | None,
        error: MinekinError,
    ) -> EventEnvelope:
        return asyncio.run(
            self.record_process_failed_async(
                kin_id=kin_id,
                run_id=run_id,
                session_id=session_id,
                generation=generation,
                error=error,
            )
        )

    async def record_process_failed_async(
        self,
        *,
        kin_id: str,
        run_id: str,
        session_id: str | None,
        generation: int | None,
        error: MinekinError,
    ) -> EventEnvelope:
        return await self._record_async(
            event_type=PROCESS_FAILED,
            kin_id=kin_id,
            run_id=run_id,
            session_id=session_id,
            generation=generation,
            client_instance_id=None,
            payload={
                "category": error.category.value,
                "retryability": error.retryability.value,
                "operation": error.operation,
                # The safe message is already redacted; the raw exception text is
                # never recorded.
                "reason": error.safe_message,
            },
        )

    async def record_session_event(
        self,
        *,
        event_type: str,
        kin_id: str,
        run_id: str,
        session_id: str | None,
        generation: int | None,
        payload: dict[str, Any],
        source: EventSource,
        trust_class: TrustClass,
    ) -> EventEnvelope:
        """Append one fact about a running session, asynchronously.

        `source` and `trust_class` are required rather than defaulted: §6 says a
        trust class may not be declared by the input itself, so every caller
        states where the fact came from. A phase the Bridge reported is the
        Bridge's filtered word; the client's exit is Core's own observation.
        """

        if event_type not in SESSION_EVENT_TYPES:
            raise ValueError(f"{event_type} is not a reviewed session event type")
        return await self._record_async(
            event_type=event_type,
            kin_id=kin_id,
            run_id=run_id,
            session_id=session_id,
            generation=generation,
            client_instance_id=None,
            payload=payload,
            source=source,
            trust_class=trust_class,
        )

    async def open_effect(self, *, effect_type: str, idempotency_key: str) -> str:
        """Record the intent to perform an effect, before performing it.

        §8 commits the acceptance and the outbox item together and only then
        attempts the effect, so a crash in between leaves the intent on the
        ledger. That is the whole point: an effect nobody recorded is an effect
        nobody can reconcile.

        An effect type this build cannot recover is refused here rather than
        written, because a row that recovery would only refuse is a row that
        stops the next start for no reason.
        """

        if recovery_action(effect_type).action is RecoveryAction.FAIL_CLOSED:
            raise ValueError(f"{effect_type} is not an effect recovery can read")
        outbox_id = EventId.new().value
        item = OutboxItem(
            outbox_id=outbox_id,
            effect_type=effect_type,
            idempotency_key=idempotency_key,
            payload=None,
            created_at_utc=self._clock.utc_now().isoformat(),
        )
        writer = SQLiteWriter(self._database)
        try:
            await writer.start()
            await SQLiteEventStore(self._database, writer).append_with_outbox([], item)
        finally:
            await writer.aclose()
        return outbox_id

    async def settle_effect(self, outbox_id: str) -> None:
        """Mark an effect finished, once its result has been recorded."""

        writer = SQLiteWriter(self._database)
        try:
            await writer.start()
            await SQLiteEventStore(self._database, writer).mark_outbox_complete(
                outbox_id, self._clock.utc_now().isoformat()
            )
        finally:
            await writer.aclose()

    async def _record_async(
        self,
        *,
        event_type: str,
        kin_id: str,
        run_id: str,
        session_id: str | None,
        generation: int | None,
        client_instance_id: str | None,
        payload: dict[str, Any],
        source: EventSource = EventSource.LAUNCHER,
        trust_class: TrustClass = TrustClass.LAUNCHER,
    ) -> EventEnvelope:
        """Read the run's next sequence and append, within one writer lifetime."""

        writer = SQLiteWriter(self._database)
        try:
            await writer.start()
            store = SQLiteEventStore(self._database, writer)
            existing = await store.read_all()
            if event_type == AUTH_POLICY_FROZEN:
                run_events = (event for event in existing if event.run_id == run_id)
                if any(
                    event.event_type in {AUTH_POLICY_FROZEN, PROCESS_STARTED, PROCESS_FAILED}
                    for event in run_events
                ):
                    raise ValueError("auth policy must be frozen once before this run starts")
            envelope = EventEnvelope(
                event_id=EventId.new().value,
                event_type=event_type,
                schema_version=SESSION_EVENT_SCHEMA_VERSION,
                kin_id=kin_id,
                run_id=run_id,
                sequence=1
                + max(
                    (event.sequence for event in existing if event.run_id == run_id),
                    default=0,
                ),
                correlation_id=CorrelationId.new().value,
                monotonic_ns=self._clock.monotonic().nanoseconds,
                observed_at_utc=self._clock.utc_now().isoformat(),
                source=source,
                trust_class=trust_class,
                payload=payload,
                payload_hash=payload_digest(payload),
                client_instance_id=client_instance_id,
                session_id=session_id,
                generation=generation,
            )
            await store.append([envelope])
            return envelope
        finally:
            await writer.aclose()


async def reconcile_outbox_async(database: Path, *, clock: Clock) -> RecoveryReport:
    """Settle what an earlier run left pending, before this one starts anything.

    The ledger owns its only write connection, so this opens the writer, lets the
    application service decide, and closes it. Async because its caller inside a
    supervised start is already in a loop and cannot nest one.
    """

    writer = SQLiteWriter(database)
    try:
        await writer.start()
        return await reconcile_pending_outbox(SQLiteEventStore(database, writer), clock=clock)
    finally:
        await writer.aclose()


def reconcile_outbox(database: Path, *, clock: Clock) -> RecoveryReport:
    """The same reconciliation for a caller that is not already running a loop."""

    return asyncio.run(reconcile_outbox_async(database, clock=clock))
