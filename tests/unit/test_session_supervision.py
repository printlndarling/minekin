"""`session start` with a live Bridge: the wiring, not the pieces.

The runtime, the classifier, the session table and the descriptor all have their
own tests. This one starts a session the way the CLI does and checks the things
only the wiring can get wrong: that the descriptor exists *before* the client
is spawned, that it lands in the session's own directory, that it carries the
digests of the plan this launch came from, and that the command stays with the
session until the client leaves instead of returning the moment it spawns.

The client here is a loopback peer that reads the descriptor the way the real
Bridge does — from the file, with no shared state.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pytest

from bridge_peer import (  # type: ignore[import-not-found]
    close_writers,
    connect,
    envelope,
    hello,
    read_frame,
    write_frame,
)
from minekin_core.adapters.bridge import bootstrap as bootstrap_module
from minekin_core.adapters.bridge.ipc import (
    ACTION_RESULT_TYPE,
    AIM_INPUT_TYPE,
    BRIDGE_HELLO_TYPE,
    CANCEL_CONNECTION_TYPE,
    CONNECT_WORLD_TYPE,
    HEARTBEAT_TYPE,
    INITIAL_OBSERVATION_TYPE,
    LOOK_INPUT_TYPE,
    MOVE_INPUT_TYPE,
    OPEN_LAN_TYPE,
    RELEASE_ALL_INPUTS_TYPE,
    USE_INPUT_TYPE,
    WORLD_OBSERVATION_TYPE,
    BridgeIpcHost,
    BridgeSession,
    monotonic_ns,
)
from minekin_core.adapters.launcher.offline_session import OFFLINE_SESSION_CANDIDATES
from minekin_core.adapters.launcher.recipe import MINECRAFT_1201_VERSION, session_capabilities
from minekin_core.adapters.launcher.saves import settings_digest, world_snapshot_digest
from minekin_core.adapters.launcher.server_profile import load_server_profile
from minekin_core.adapters.launcher.stop_request import (
    StopReceipt,
    StopRelease,
    StopRequest,
    read_receipt,
    read_request,
    write_request,
)
from minekin_core.adapters.launcher.supervisor import ProcessSupervisor
from minekin_core.adapters.sqlite.connection import connect_reader
from minekin_core.adapters.sqlite.identity_store import read_identity_root
from minekin_core.adapters.sqlite.session_log import (
    AUTH_POLICY_FROZEN,
    AUTONOMOUS_RUN_HALTED,
    CLIENT_EXITED,
    HELLO_ACCEPTED,
    INPUT_LEASE_GRANTED,
    INPUT_REFUSED,
    INPUT_RELEASED,
    JOIN_OBSERVED,
    PLAYABLE_ESTABLISHED,
    PROCESS_STARTED,
    RESOURCE_PACK_POLICY_APPLIED,
    SESSION_IDENTITY_COMPARED,
    SESSION_INTERRUPTED,
    SESSION_PAUSED,
    SESSION_RESUMED,
    SESSION_STATE_TRANSITIONED,
)
from minekin_core.application.action_outcomes import ActionOutcomeRegistry
from minekin_core.application.autonomous_play import (
    PAUSE_STATE_PAUSED,
    PAUSE_STATE_RUNNING,
    AutonomousAsk,
)
from minekin_core.application.player_mind import SKILL_OFFER
from minekin_core.application.ports.clock import FakeClock
from minekin_core.application.skill_plan import SkillPlan
from minekin_core.application.world_skills import SkillCall
from minekin_core.cli import session as session_module
from minekin_core.cli.session import (
    IPC_DIRECTORY,
    SessionLaunch,
    session_overlay_path,
    start_and_supervise,
)
from minekin_core.cli.session_runtime import SessionOutcome, SessionRun
from minekin_core.domain.connection import ConnectionState
from minekin_core.domain.errors import MinekinError
from minekin_core.domain.offline_identity import OfflineIdentityMaterial
from minekin_core.domain.replay import explicit_transitions, project_transitions
from minekin_core.domain.session_state import SessionState
from minekin_core.generated.minekin.v1 import (
    control_pb2,
    envelope_pb2,
    observation_pb2,
    session_pb2,
)
from session_support import (  # type: ignore[import-not-found]
    PROFILE,
    STUB_PID,
    fabricated,
    first_snapshot,
    ready_data_root,
    run_root,
)

SESSION_ID = "session-01"


def test_cancel_after_ipc_preparation_closes_listener_without_spawning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = ready_data_root(tmp_path, monkeypatch)
    closed: list[bool] = []
    original_close = BridgeIpcHost.close

    async def close(host: BridgeIpcHost) -> None:
        await original_close(host)
        closed.append(True)

    async def forbidden_launch(*args: Any, **kwargs: Any) -> SessionLaunch:
        raise AssertionError("A cancelled prepared launch must not spawn")

    def cancel() -> None:
        raise RuntimeError("cancelled before launch")

    monkeypatch.setattr(BridgeIpcHost, "close", close)
    monkeypatch.setattr(session_module, "launch_prepared_async", forbidden_launch)
    with pytest.raises(RuntimeError, match="cancelled before launch"):
        asyncio.run(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=1,
                before_client_launch=cancel,
            )
        )
    assert closed == [True]


GENERATION = 1
JAVA = Path("/usr/lib/jvm/temurin-21/bin/java")
CONNECTION_LIFECYCLE_TYPE = "minekin.v1.ConnectionLifecycle"
REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SERVER_PROFILE = (
    REPOSITORY_ROOT / "tests" / "fixtures" / "runtime-input" / "controlled-offline-server.json"
)
# The phases a client reports on its way into a world, in the only order the
# frozen connection table allows. It stops at the join: PLAYABLE is not a phase
# a Bridge announces, it is Core's conclusion about a snapshot it admitted.
CONNECTED_PHASES: tuple[observation_pb2.ConnectionPhase, ...] = (
    observation_pb2.CONNECTION_PHASE_RESOLVING,
    observation_pb2.CONNECTION_PHASE_LOGIN_NEGOTIATING,
    observation_pb2.CONNECTION_PHASE_PLAY_INIT,
    observation_pb2.CONNECTION_PHASE_JOIN_SEEN,
)


def _material(root: Path) -> OfflineIdentityMaterial:
    """The identity this Kin was created with, read from the ledger's own store."""

    connection = connect_reader(root / "kin" / "kin-01" / "kin.sqlite3")
    try:
        return read_identity_root(connection).material
    finally:
        connection.close()


async def _wait_until(
    predicate: Callable[[], bool], *, what: str = "the condition", timeout: float = 5.0
) -> None:
    """Name the thing that never happened, because a wall-clock wait that expires
    on a loaded machine is otherwise indistinguishable from a dead session."""

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() > deadline:
            raise TimeoutError(f"{what} never held")
        await asyncio.sleep(0.005)


class LiveProcess:
    """A client that stays alive until the test retires it."""

    pid = STUB_PID

    def __init__(self) -> None:
        self.exited = False

    def poll(self) -> int | None:
        return 0 if self.exited else None


def descriptor_path(tmp_path: Path) -> Path:
    overlay = session_overlay_path(run_root(tmp_path), SESSION_ID, GENERATION)
    return overlay / IPC_DIRECTORY / "bridge-bootstrap.pb"


def live_supervisor(process: LiveProcess, descriptor: Path, seen: list[bool]) -> ProcessSupervisor:
    """A supervisor that records whether the descriptor existed when it spawned.

    That is the whole ordering claim: a client spawned before the descriptor is
    written starts, looks for it, and refuses to come up.
    """

    def spawn(*args: object, **kwargs: object) -> object:
        seen.append(descriptor.is_file())
        return process

    return ProcessSupervisor(clock=FakeClock(), spawn=cast(Any, spawn), log_directory=None)


def test_session_start_hosts_the_bridge_and_stays_until_the_client_leaves(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    path = descriptor_path(tmp_path)
    spawned_with_descriptor: list[bool] = []
    supervisor = live_supervisor(process, path, spawned_with_descriptor)
    reviewed = fabricated()[0]

    async def scenario() -> tuple[SessionLaunch, SessionRun, session_pb2.BridgeBootstrapDescriptor]:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
            )
        )

        # The client can only find its descriptor if it was written before the
        # spawn, which is the ordering this test exists to pin.
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())

        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        core_hello = await asyncio.wait_for(read_frame(control_reader), 5)
        assert core_hello.message_type == "minekin.v1.CoreHello"

        process.exited = True
        launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return launch, run, descriptor

    launch, run, descriptor = asyncio.run(scenario())

    assert run.outcome is SessionOutcome.CLIENT_EXITED
    assert run.session_state is SessionState.STOPPED
    assert launch.identity.pid == STUB_PID
    assert launch.session_id == SESSION_ID
    assert launch.overlay == str(path.parent.parent)
    assert spawned_with_descriptor == [True]

    assert descriptor.kin_id == "kin-01"
    assert descriptor.session_id == SESSION_ID
    assert descriptor.generation == GENERATION
    # The plan is what binds Core and the client; a descriptor that named any
    # other bundle would be proving a launch that never happened.
    assert descriptor.bundle_digest == reviewed["plan_sha256"]
    assert descriptor.bridge_digest == reviewed["bridge_source_sha256"]
    assert len(descriptor.launch_nonce) == 32


def _ledger_rows(database: Path) -> list[tuple[str, str, str]]:
    """Event type, source and trust class in the order the ledger holds them."""

    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT event_type, source, trust_class FROM event ORDER BY position"
        ).fetchall()
    finally:
        connection.close()
    return [(str(row[0]), str(row[1]), str(row[2])) for row in rows]


def _outbox_rows(database: Path) -> list[tuple[str, str]]:
    """Effect type and status, in the order the ledger's outbox holds them."""

    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT effect_type, status FROM outbox ORDER BY rowid"
        ).fetchall()
    finally:
        connection.close()
    return [(str(row[0]), str(row[1])) for row in rows]


def _ledger_transitions(database: Path) -> list[tuple[str, str]]:
    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT payload_json FROM event WHERE event_type = ? ORDER BY position",
            (SESSION_STATE_TRANSITIONED,),
        ).fetchall()
    finally:
        connection.close()
    transitions: list[tuple[str, str]] = []
    for (encoded,) in rows:
        payload = cast(dict[str, str], json.loads(str(encoded)))
        transitions.append((payload["from"], payload["to"]))
    return transitions


def test_session_start_records_what_the_run_observed(tmp_path: Path, monkeypatch: Any) -> None:
    """§7: the service that decides a transition is the one that persists it."""

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> SessionRun:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)

        # The handshake fact is written while the session is still running, not
        # reconstructed at the end: a timeline that only appears on exit is not
        # a timeline.
        await _wait_until(lambda: any(row[0] == HELLO_ACCEPTED for row in _ledger_rows(database)))
        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return run

    run = asyncio.run(scenario())

    assert run.outcome is SessionOutcome.CLIENT_EXITED
    rows = _ledger_rows(database)
    assert [row for row in rows if row[0] != SESSION_STATE_TRANSITIONED] == [
        (AUTH_POLICY_FROZEN, "CORE", "CORE"),
        (PROCESS_STARTED, "LAUNCHER", "LAUNCHER"),
        # Core verified the proof, so acceptance is Core's own conclusion.
        (HELLO_ACCEPTED, "CORE", "CORE"),
        (CLIENT_EXITED, "CORE", "CORE"),
    ]
    assert _ledger_transitions(database) == [
        ("STOPPED", "PREPARING"),
        ("PREPARING", "STARTING_CLIENT"),
        ("STARTING_CLIENT", "WAITING_BRIDGE"),
        ("WAITING_BRIDGE", "HANDSHAKING"),
        ("HANDSHAKING", "READY_MENU"),
        ("READY_MENU", "STOPPING"),
        ("STOPPING", "STOPPED"),
    ]
    assert sum(row[0] == SESSION_STATE_TRANSITIONED for row in rows) == len(
        _ledger_transitions(database)
    )
    connection = sqlite3.connect(database)
    try:
        ledger_payloads = [
            json.loads(str(payload))
            for (payload,) in connection.execute("SELECT payload_json FROM event ORDER BY position")
        ]
    finally:
        connection.close()
    projection = project_transitions(explicit_transitions(ledger_payloads))
    assert projection.state is SessionState.STOPPED


def test_a_handshake_that_never_completes_is_recorded_as_an_interruption(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> SessionRun:
        _launch, run = await asyncio.wait_for(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=0.2,
                exit_poll_s=0.01,
            ),
            10,
        )
        return run

    run = asyncio.run(scenario())

    assert run.outcome is SessionOutcome.HANDSHAKE_TIMEOUT
    rows = _ledger_rows(database)
    assert [row[0] for row in rows if row[0] != SESSION_STATE_TRANSITIONED] == [
        AUTH_POLICY_FROZEN,
        PROCESS_STARTED,
        SESSION_INTERRUPTED,
    ]
    # No hello was ever accepted, so none may be claimed.
    assert all(row[0] != HELLO_ACCEPTED for row in rows)


def test_a_client_that_never_proves_itself_ends_the_session(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])

    async def scenario() -> SessionRun:
        _launch, run = await asyncio.wait_for(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=0.2,
                exit_poll_s=0.01,
            ),
            10,
        )
        return run

    run = asyncio.run(scenario())

    assert run.outcome is SessionOutcome.HANDSHAKE_TIMEOUT
    assert run.session_state is SessionState.STOPPED
    # The client is still there; the session is not, which is what lets the
    # operator decide whether to stop it or look at its logs.
    assert process.exited is False


async def _wait_for_control_message(
    reader: asyncio.StreamReader, message_type: str, *, timeout: float = 5.0
) -> envelope_pb2.Envelope:
    """Read control frames until one carries the type asked for.

    Heartbeats share the control channel, so "the next frame" is not what any of
    this is about: the next *command* is.
    """

    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise TimeoutError(f"no {message_type} arrived")
        frame = await asyncio.wait_for(read_frame(reader), remaining)
        if frame.message_type == message_type:
            return frame


def _lifecycle(
    bridge: BridgeSession,
    command: control_pb2.ConnectWorld,
    phase: observation_pb2.ConnectionPhase,
    *,
    policy: control_pb2.ResourcePackPolicy | None = None,
) -> observation_pb2.ConnectionLifecycle:
    """One phase report, naming the profile the command named.

    A report that named another profile would be describing somebody else's
    connection, and Core refusing it is the point of the binding — so the fake
    client here echoes back what it was actually told, the way a real one would.

    `policy` is the exception to that echo: the resource-pack policy a real Bridge
    reports is the one it read off the server record it built, so the fake names
    one only when the scenario says it did, and nothing otherwise.
    """

    return observation_pb2.ConnectionLifecycle(
        generation=bridge.generation,
        server_profile_id=command.server_profile_id,
        server_profile_revision=command.server_profile_revision,
        phase=phase,
        failure_reason=observation_pb2.ADMISSION_FAILURE_REASON_UNSPECIFIED,
        terminal=False,
        applied_resource_pack_policy=(
            control_pb2.RESOURCE_PACK_POLICY_UNSPECIFIED if policy is None else policy
        ),
    )


def test_a_named_server_profile_becomes_one_connect_command(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Core asks the proved client to join the saved world, and the reports bind.

    This is the seam the contract describes: the client proves its bundle and
    schema first, and only then is it told where to go. Everything the command
    carries is read back and compared against the profile fixture itself, so the
    assertion is about the profile being the only source rather than about a copy
    of its values.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"
    profile = load_server_profile(SERVER_PROFILE)

    async def scenario() -> tuple[SessionRun, control_pb2.ConnectWorld, envelope_pb2.Envelope]:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
                server_profile=SERVER_PROFILE,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)

        frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
        command = control_pb2.ConnectWorld.FromString(frame.payload)

        for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
            # The policy is named on the one report that created the connection,
            # which is the phase a real Bridge reads it back at. The value here is
            # the fake's own reading rather than a copy of the command's; what
            # Core made of it is asserted against the profile below.
            read_back = control_pb2.RESOURCE_PACK_POLICY_DENY if sequence == 1 else None
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    _lifecycle(bridge, command, phase, policy=read_back).SerializeToString(
                        deterministic=True
                    ),
                ),
            )

        # Then the first snapshot, which is what makes the attempt playable —
        # Core validates it, and the Bridge's word is not what decides.
        await write_frame(
            event_writer,
            envelope(
                bridge,
                INITIAL_OBSERVATION_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 1,
                first_snapshot(
                    generation=bridge.generation, material=_material(root)
                ).SerializeToString(deterministic=True),
            ),
        )

        # The join has to reach the ledger *while the session is still running*:
        # a timeline assembled at exit is not a timeline.
        await _wait_until(
            lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database))
        )
        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return run, command, frame

    run, command, frame = asyncio.run(scenario())

    assert command.server_profile_id == profile.profile_id
    assert command.server_profile_revision == profile.revision
    assert command.original_host == profile.host
    assert command.port == profile.port
    assert command.resource_pack_policy == control_pb2.RESOURCE_PACK_POLICY_DENY
    assert command.request_id
    # The deadline is Core's own clock, and it is the *duration* to the envelope's
    # stamp that the Bridge can act on: the two stamps share an origin, and this
    # asserts the difference is the timeout that was asked for rather than a
    # number that merely looks plausible.
    remaining = command.deadline_monotonic_ns - frame.monotonic_ns
    assert 0 < remaining <= 30 * 1_000_000_000

    assert run.connection_state is ConnectionState.PLAYABLE
    assert run.outcome is SessionOutcome.CLIENT_EXITED
    rows = _ledger_rows(database)
    assert [row[0] for row in rows if row[0] != SESSION_STATE_TRANSITIONED] == [
        AUTH_POLICY_FROZEN,
        PROCESS_STARTED,
        HELLO_ACCEPTED,
        RESOURCE_PACK_POLICY_APPLIED,
        JOIN_OBSERVED,
        SESSION_IDENTITY_COMPARED,
        PLAYABLE_ESTABLISHED,
        CLIENT_EXITED,
    ]
    # The join is the Bridge's report, so it is recorded as such — and being
    # playable is Core's own conclusion from a snapshot it admitted, so it is
    # recorded as Core's. §6 says a trust class may not be self-declared, and
    # naming the Bridge as the source of Core's verdict would be exactly that.
    # The identity row is the same kind of fact: what Core decided about a report,
    # which is why it cannot be the Bridge's word either.
    observed_rows = [row for row in rows if row[0] != SESSION_STATE_TRANSITIONED]
    assert observed_rows[3] == (RESOURCE_PACK_POLICY_APPLIED, "BRIDGE", "BRIDGE_FILTERED")
    assert observed_rows[4] == (JOIN_OBSERVED, "BRIDGE", "BRIDGE_FILTERED")
    assert observed_rows[5] == (SESSION_IDENTITY_COMPARED, "CORE", "CORE")
    assert observed_rows[6] == (PLAYABLE_ESTABLISHED, "CORE", "CORE")
    # The stored fact is the one the Bridge named, and it is compared against the
    # profile rather than against the command Core sent: a run that connected with
    # a different policy has to show that, which is the whole reason the field
    # exists. One row per named report, with no merging, so the run's own answers
    # stay readable instead of being reduced to a verdict here.
    assert _ledger_payloads_of(database, RESOURCE_PACK_POLICY_APPLIED) == [
        {"generation": GENERATION, "resource_pack_policy": profile.resource_pack_policy}
    ]
    # The identity record is the comparison itself: the candidate this launch was
    # asked to test, the report taken verbatim, and what the two agreed on. The
    # username and UUID are re-derived here from the identity the data root was
    # created with rather than from what the row says, because a row that recorded
    # whatever it liked would pass an assertion that read it back to itself.
    material = _material(root)
    assert _ledger_payloads_of(database, SESSION_IDENTITY_COMPARED) == [
        {
            "session_id": SESSION_ID,
            "generation": GENERATION,
            "identity_candidate_id": OFFLINE_SESSION_CANDIDATES[0].candidate_id,
            "session_username": material.username,
            "session_uuid": material.uuid_canonical,
            "observed_account_type": "LEGACY",
            "client_id_present": False,
            "xuid_present": False,
            "credential_values_exposed": False,
            "matched": True,
            "mismatches": [],
        }
    ]
    # These two writes come from the event reader, which the session cancels on
    # its way out — the first writes the runtime had ever made from a task that
    # gets cancelled. A writer interrupted mid-close used to strand its
    # non-daemon thread, and a thread nothing will ever stop is a process that
    # never exits: the symptom was the interpreter hanging after every test had
    # passed, with no failing assertion to point at it.
    assert [thread.name for thread in threading.enumerate() if "sqlite-writer" in thread.name] == []


def test_an_attempt_that_outlives_its_deadline_is_cancelled_by_core(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Core stops meaning an attempt when the deadline it sent passes.

    The deadline already rides inside `ConnectWorld` so the Bridge can refuse a
    command that is stale by the time it reads one. This is the other half, and
    nothing did it before: a client sitting in a black hole left Core waiting for
    a world that was never coming. The session must *not* end because of it —
    cancelling an attempt is one more thing that happens during a run.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> tuple[
        SessionRun, control_pb2.CancelConnection, control_pb2.ConnectWorld
    ]:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
                # Short enough that the test waits rather than sleeps, and long
                # enough that the connect command is on the wire first.
                connection_timeout=0.3,
                server_profile=SERVER_PROFILE,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)

        connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
        # No lifecycle report at all: the attempt is still in flight, which is
        # the only state in which a deadline can pass.
        cancel_frame = await _wait_for_control_message(control_reader, CANCEL_CONNECTION_TYPE)

        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return (
            run,
            control_pb2.CancelConnection.FromString(cancel_frame.payload),
            control_pb2.ConnectWorld.FromString(connect_frame.payload),
        )

    run, cancel, connect_command = asyncio.run(scenario())

    # The cancel names the attempt it is about: a generation that did not match
    # would be Core cancelling something else.
    assert cancel.generation == connect_command.generation
    assert cancel.reason == control_pb2.CONNECTION_CANCEL_REASON_TIMEOUT
    assert cancel.request_id

    assert run.connection_cancelled == "TIMEOUT"
    assert run.connection_cancel_failed is False
    # The session carried on: the client is what ends a run, not a deadline.
    assert run.outcome is SessionOutcome.CLIENT_EXITED
    assert run.events_applied == 0
    interrupted = [row for row in _ledger_rows(database) if row[0] == SESSION_INTERRUPTED]
    assert interrupted == []


def test_a_session_with_no_server_profile_is_never_told_to_connect(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Naming no world is a supported way to run, and it must stay one."""

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> tuple[SessionRun, list[str]]:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)

        # The control channel is live — heartbeats keep arriving — and none of
        # what arrives is a command. Frames having arrived is what makes the
        # absence meaningful rather than a read that simply did not happen.
        seen: list[str] = []
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 1.5
        while len(seen) < 2 and loop.time() < deadline:
            try:
                frame = await asyncio.wait_for(read_frame(control_reader), 1.0)
            except TimeoutError:
                break
            seen.append(frame.message_type)
        assert seen, "no frames arrived, so this proves nothing"

        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return run, seen

    run, seen = asyncio.run(scenario())

    assert CONNECT_WORLD_TYPE not in seen
    assert run.connection_state is None
    assert run.events_applied == 0
    assert [row[0] for row in _ledger_rows(database) if row[0] != SESSION_STATE_TRANSITIONED] == [
        AUTH_POLICY_FROZEN,
        PROCESS_STARTED,
        HELLO_ACCEPTED,
        CLIENT_EXITED,
    ]


def test_an_unusable_server_profile_is_refused_before_the_client_starts(
    tmp_path: Path, monkeypatch: Any
) -> None:
    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    spawned: list[bool] = []
    supervisor = live_supervisor(process, descriptor_path(tmp_path), spawned)
    unusable = tmp_path / "server.json"
    unusable.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "profile_id": "somewhere-on-the-network",
                "host": "mc.example.invalid",
                "port": 25565,
                "auth_mode": "offline",
                "minecraft_version": "1.21.4",
                "visibility": "isolated_test_only",
                "resource_pack_policy": "deny",
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(MinekinError, match="loopback"):
        asyncio.run(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                server_profile=unusable,
            )
        )

    # Nothing was created and nothing was spawned: the profile is read before the
    # run begins, so an unusable one costs nothing but the error message.
    assert spawned == []
    assert not descriptor_path(tmp_path).exists()


def _ledger_payloads(database: Path) -> list[str]:
    """The recorded payloads, in order, as the ledger holds them."""

    connection = sqlite3.connect(database)
    try:
        rows = connection.execute("SELECT payload_json FROM event ORDER BY position").fetchall()
    finally:
        connection.close()
    return [str(row[0]) for row in rows]


def _ledger_payloads_of(database: Path, event_type: str) -> list[dict[str, Any]]:
    """The parsed payloads of one event type, in the order the ledger holds them."""

    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT payload_json FROM event WHERE event_type = ? ORDER BY position",
            (event_type,),
        ).fetchall()
    finally:
        connection.close()
    return [cast(dict[str, Any], json.loads(str(row[0]))) for row in rows]


def test_a_rejected_login_reaches_the_ledger_with_its_category(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """A failure whose category is dropped is a failure nobody can act on.

    The Bridge classifies what a server said into a stable enum and puts that on
    the wire; this asserts the other end of that: the category survives Core's
    reading of the report and lands in the ledger next to the phase, so evidence
    says *why* a Kin could not enter a world and not merely that it could not.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> None:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
                server_profile=SERVER_PROFILE,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)
        frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
        command = control_pb2.ConnectWorld.FromString(frame.payload)

        # The server refused this Kin: the Bridge says so with the stable enum
        # it classified the server's sentence into, and the failure is terminal.
        # RESOLVING comes first because §7's table only lets a session reach the
        # connection states *through* the attempt — a failure reported without it
        # is out of order, which is a rule this repository already pins.
        for sequence, (phase, reason, terminal) in enumerate(
            (
                (
                    observation_pb2.CONNECTION_PHASE_RESOLVING,
                    observation_pb2.ADMISSION_FAILURE_REASON_UNSPECIFIED,
                    False,
                ),
                (
                    observation_pb2.CONNECTION_PHASE_FAILED,
                    observation_pb2.ADMISSION_FAILURE_REASON_WHITELIST_REJECTED,
                    True,
                ),
            ),
            start=1,
        ):
            lifecycle = observation_pb2.ConnectionLifecycle(
                generation=bridge.generation,
                server_profile_id=command.server_profile_id,
                server_profile_revision=command.server_profile_revision,
                phase=phase,
                failure_reason=reason,
                terminal=terminal,
            )
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    lifecycle.SerializeToString(deterministic=True),
                ),
            )
        await _wait_until(
            lambda: any(
                json.loads(row).get("phase") == "FAILED" for row in _ledger_payloads(database)
            )
        )
        process.exited = True
        await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)

    asyncio.run(scenario())

    payloads = _ledger_payloads(database)
    connection = sqlite3.connect(database)
    try:
        policy_rows = connection.execute(
            "SELECT position, source, trust_class, payload_json FROM event "
            "WHERE event_type='AuthPolicyFrozen'"
        ).fetchall()
        process_position = connection.execute(
            "SELECT position FROM event WHERE event_type='SessionProcessStarted'"
        ).fetchone()
    finally:
        connection.close()
    assert len(policy_rows) == 1
    assert process_position is not None and policy_rows[0][0] < process_position[0]
    assert policy_rows[0][1:3] == ("CORE", "CORE")
    assert json.loads(policy_rows[0][3]) == {
        "auth_mode": "offline",
        "online_adapter_enabled": False,
        "server_profile_id": load_server_profile(SERVER_PROFILE).profile_id,
        "server_profile_revision": load_server_profile(SERVER_PROFILE).revision,
    }
    interrupted = next(row for row in payloads if json.loads(row).get("phase") == "FAILED")
    assert json.loads(interrupted) == {
        "phase": "FAILED",
        "reason": "ADMISSION_FAILURE_REASON_WHITELIST_REJECTED",
    }
    # The server's own sentence has no channel into a product event; only the
    # category does.
    assert all("white-listed" not in row for row in payloads)


async def _joined_run(*, root: Path, hold_at: str | None) -> tuple[SessionRun, Path]:
    """One run that reaches the join and then stops, with a hold asked for.

    The phases are the ones a real run reports, in order, because the session's
    table only lets it reach a connection state *through* the attempt: a join
    reported without the phases before it is out of order.
    """

    process = LiveProcess()
    path = descriptor_path(root)
    supervisor = live_supervisor(process, path, [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"
    arguments: dict[str, Any] = {} if hold_at is None else {"hold_at": hold_at}
    running = asyncio.create_task(
        start_and_supervise(
            root=root,
            profile=PROFILE,
            java_executable=JAVA,
            session_id=SESSION_ID,
            generation=GENERATION,
            supervisor_factory=lambda _logs: supervisor,
            handshake_timeout=5.0,
            exit_poll_s=0.01,
            server_profile=SERVER_PROFILE,
            hold_forward=8.0,
            **arguments,
        )
    )
    await _wait_until(path.is_file)
    descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
    bridge = BridgeSession(
        kin_id=descriptor.kin_id,
        session_id=descriptor.session_id,
        generation=descriptor.generation,
        client_instance_id=descriptor.client_instance_id,
        bundle_digest=descriptor.bundle_digest,
        bridge_digest=descriptor.bridge_digest,
        minecraft_version="1.21.4",
        fabric_loader_version="0.16.9",
        launch_nonce=descriptor.launch_nonce,
        session_key=descriptor.session_key,
    )
    control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
    _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
    await write_frame(
        control_writer,
        envelope(
            bridge,
            BRIDGE_HELLO_TYPE,
            envelope_pb2.CHANNEL_CONTROL,
            1,
            hello(bridge).SerializeToString(deterministic=True),
        ),
    )
    await asyncio.wait_for(read_frame(control_reader), 5)
    frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
    command = control_pb2.ConnectWorld.FromString(frame.payload)
    for sequence, phase in enumerate(
        (
            observation_pb2.CONNECTION_PHASE_RESOLVING,
            observation_pb2.CONNECTION_PHASE_LOGIN_NEGOTIATING,
            observation_pb2.CONNECTION_PHASE_PLAY_INIT,
            observation_pb2.CONNECTION_PHASE_JOIN_SEEN,
        ),
        start=1,
    ):
        await write_frame(
            event_writer,
            envelope(
                bridge,
                CONNECTION_LIFECYCLE_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                sequence,
                _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
            ),
        )
    await _wait_until(lambda: any(row[0] == JOIN_OBSERVED for row in _ledger_rows(database)))
    # The answer, if there is one, is written by the reader that reported the
    # join and lands a moment after it. A run that asked has asked by now; a run
    # that did not will never ask.
    await asyncio.sleep(0.3)
    process.exited = True
    _launch, run = await asyncio.wait_for(running, 10)
    await close_writers(control_writer, event_writer)
    return run, database


def _ledger_facts(database: Path) -> list[tuple[str, dict[str, Any]]]:
    """Every recorded event, as its type and its decoded payload, in order."""

    return [
        (kind, json.loads(payload))
        for (kind, _source, _trust), payload in zip(
            _ledger_rows(database), _ledger_payloads(database), strict=True
        )
    ]


def test_a_hold_asked_for_at_the_join_is_refused_and_the_refusal_is_recorded(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The contract's L4 invariant, made testable instead of assumed.

    "A lease is obtained only after the join *and* the first snapshot" is a rule
    about when Core may drive a client, and nothing could test it: Core only ever
    asked at the moment that succeeds, and an invariant nothing is allowed to
    violate is one nobody has evidence for. `--hold-at join` asks too early on
    purpose, and what comes back is the evidence — the arbiter's refusal, with
    its own reason, in the ledger, and no lease anywhere.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    run, database = asyncio.run(_joined_run(root=root, hold_at="join"))

    facts = _ledger_facts(database)
    kinds = [kind for kind, _ in facts]
    assert JOIN_OBSERVED in kinds
    assert INPUT_LEASE_GRANTED not in kinds
    assert [payload for kind, payload in facts if kind == INPUT_REFUSED] == [
        {
            "phase": "JOIN_SEEN",
            "capabilities": ["control.move.v1"],
            "refusals": ["NOT_PLAYABLE"],
        }
    ]
    # In the run's own order: the world the Kin joined, and then the answer to a
    # request made before there was anything in it to drive.
    assert kinds.index(JOIN_OBSERVED) < kinds.index(INPUT_REFUSED)

    # Nothing was sent, and being refused did not end the run: a client is what
    # ends a run, and a hold that was refused is not a reason to stop.
    assert run.input_refusal == "NOT_PLAYABLE"
    assert run.outcome is SessionOutcome.CLIENT_EXITED
    # No snapshot was admitted, which is the whole reason the answer was no.
    assert run.snapshots_admitted == 0
    assert run.connection_cancelled == ""


def test_a_hold_asked_for_by_default_is_not_asked_for_at_the_join(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The other half of the same rule, and the reason the phase is a choice.

    Without `--hold-at`, a run that has joined and is not yet playable has asked
    for nothing — so there is no refusal to record, and a run whose world arrives
    normally carries no refusal it did not earn.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    run, database = asyncio.run(_joined_run(root=root, hold_at=None))

    facts = _ledger_facts(database)
    kinds = [kind for kind, _ in facts]
    assert JOIN_OBSERVED in kinds
    assert INPUT_REFUSED not in kinds
    assert INPUT_LEASE_GRANTED not in kinds
    assert run.input_refusal == ""


def test_asking_when_to_hold_without_a_hold_is_refused(tmp_path: Path, monkeypatch: Any) -> None:
    """A phase with no request behind it is not a run.

    `--hold-at` says *when* to ask for input, so a run that asks when without
    asking what is an operator error rather than a default nobody chose.
    """

    root = ready_data_root(tmp_path, monkeypatch)

    with pytest.raises(MinekinError, match="--hold-at needs a hold"):
        asyncio.run(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                handshake_timeout=5.0,
                hold_at="join",
            )
        )


async def _control_types_after(
    reader: asyncio.StreamReader, *, quiet_for: float = 0.2, limit: int = 32
) -> list[str]:
    """Every control message type until the channel has been quiet for a while.

    "Nothing more was sent" is a claim about absence, so it needs a window: the
    window is the quiet, and the limit is there so a channel that never goes quiet
    ends the test rather than hanging it.
    """

    seen: list[str] = []
    for _ in range(limit):
        try:
            frame = await asyncio.wait_for(read_frame(reader), quiet_for)
        except TimeoutError:
            break
        seen.append(frame.message_type)
    return seen


def test_no_input_is_replayed_after_an_ambiguous_disconnect(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The dangerous-replay invariant: a command sent once is never sent again.

    The Bridge reports that the world is gone while the lease is still Core's to
    hold, and the report carries no failure reason — which is the ambiguous case
    by this repository's own rule: a disconnect *with* a reason is a session the
    server ended, and one without is a session that ended. Core cannot tell from
    it whether the last command arrived, and the safe answer to that is to stop
    meaning it: the lease is withdrawn, and the command is not repeated. A
    replayed move or use is an action taken twice on a world that may already have
    acted on the first one.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> tuple[SessionRun, list[str]]:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
                server_profile=SERVER_PROFILE,
                hold_forward=30.0,
            )
        )
        path = descriptor_path(root)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)
        connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
        command = control_pb2.ConnectWorld.FromString(connect_frame.payload)

        for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
                ),
            )
        await write_frame(
            event_writer,
            envelope(
                bridge,
                INITIAL_OBSERVATION_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 1,
                first_snapshot(
                    generation=bridge.generation, material=_material(root)
                ).SerializeToString(deterministic=True),
            ),
        )
        await _wait_until(
            lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database))
        )

        # The lease's own command, which is the one that must never be repeated.
        await _wait_for_control_message(control_reader, MOVE_INPUT_TYPE)

        # The world goes away, with nothing said about why.
        await write_frame(
            event_writer,
            envelope(
                bridge,
                CONNECTION_LIFECYCLE_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 2,
                observation_pb2.ConnectionLifecycle(
                    generation=bridge.generation,
                    server_profile_id=command.server_profile_id,
                    server_profile_revision=command.server_profile_revision,
                    phase=observation_pb2.CONNECTION_PHASE_DISCONNECTED,
                    failure_reason=observation_pb2.ADMISSION_FAILURE_REASON_UNSPECIFIED,
                    terminal=True,
                ).SerializeToString(deterministic=True),
            ),
        )
        await _wait_until(
            lambda: any(row[0] == SESSION_INTERRUPTED for row in _ledger_rows(database))
        )

        seen = await _control_types_after(control_reader)
        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return run, seen

    run, seen = asyncio.run(scenario())

    inputs = {MOVE_INPUT_TYPE, LOOK_INPUT_TYPE, USE_INPUT_TYPE}
    assert [kind for kind in seen if kind in inputs] == []
    # The lease was real — otherwise "nothing was replayed" would be true of a run
    # that never sent anything in the first place.
    kinds = [row[0] for row in _ledger_rows(database)]
    assert INPUT_LEASE_GRANTED in kinds
    assert run.outcome is SessionOutcome.CLIENT_EXITED


def test_a_deadline_does_not_cancel_a_world_the_kin_is_already_in(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The deadline bounds how long a world may take to arrive, and nothing else.

    Found by a fault injection rather than by reading: the default thirty seconds
    expires while a Kin is walking, and the cancel that followed closed a healthy
    connection — and, because a cancel clears the generation the Bridge needs to
    attribute a later report, it also made the world's own death unreportable. An
    attempt at PLAYABLE is neither finished nor unfinished; it has stopped being
    an attempt.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"
    # The attempt's window, and the margin it is waited out by. Both halves of the
    # timing claim are measured rather than assumed from a fixed sleep: a window
    # shorter than the test's own frame delivery loses a race on a loaded machine,
    # and the cancel that follows closes a world the Kin was already arriving in.
    window = 3.0
    past_the_window = 0.2

    async def scenario() -> tuple[SessionRun, list[str], float]:
        launched = time.monotonic()
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
                server_profile=SERVER_PROFILE,
                connection_timeout=window,
            )
        )
        path = descriptor_path(root)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)
        connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
        command = control_pb2.ConnectWorld.FromString(connect_frame.payload)
        for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
                ),
            )
        await write_frame(
            event_writer,
            envelope(
                bridge,
                INITIAL_OBSERVATION_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 1,
                first_snapshot(
                    generation=bridge.generation, material=_material(root)
                ).SerializeToString(deterministic=True),
            ),
        )
        await _wait_until(
            lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database)),
            what="the world was reached",
        )
        arrived = time.monotonic() - launched
        # Past the deadline the command carries, on the clock Core stamped it with:
        # the wait is read off the wire rather than assumed from a constant that has
        # to guess how long the delivery took.
        remaining_ns = command.deadline_monotonic_ns - monotonic_ns()
        if remaining_ns > 0:
            await asyncio.sleep(remaining_ns / 1_000_000_000 + past_the_window)

        seen = await _control_types_after(control_reader)
        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return run, seen, arrived

    run, seen, arrived = asyncio.run(scenario())

    # The world arrived while the attempt still had a window to arrive in, and the
    # run went past that window without taking the world away.
    assert arrived < window
    assert CANCEL_CONNECTION_TYPE not in seen
    assert run.connection_cancelled == ""
    # And the session is still in the world it reached, which is what the cancel
    # would have taken away.
    assert run.connection_state is ConnectionState.PLAYABLE
    kinds = [row[0] for row in _ledger_rows(database)]
    assert kinds[-1] == CLIENT_EXITED


def _prepared_world(tmp_path: Path) -> Path:
    """A save the way an operator hands one over: a level and the terrain beside it."""

    save = tmp_path / "prepared-world"
    (save / "region").mkdir(parents=True)
    (save / "level.dat").write_bytes(b"a level.dat\n")
    (save / "region" / "r.0.0.mca").write_bytes(b"region bytes\n")
    return save


def test_a_host_session_enters_the_world_it_was_given(tmp_path: Path, monkeypatch: Any) -> None:
    """The wiring, end to end: seeded into the overlay, named on the run, passed to the client.

    All three have to hold at once for the session to be a host. A world that is
    seeded but never entered is a client at the title screen, and a client told
    to enter a world it was never given is a client that fails to start — so the
    test asserts the world is on disk *and* on the command line *and* in the run
    document, rather than any one of those being taken for the others.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    save = _prepared_world(tmp_path)
    process = LiveProcess()
    asked: list[str | None] = []

    def recording_plan(
        _profile: Path, *, workspace_root: Path | None = None, world_name: str | None = None
    ) -> dict[str, Any]:
        asked.append(world_name)
        return fabricated()[0]

    # `ready_data_root` stands the plan in for the reviewed bundle, which this
    # host cannot launch. What is recorded here is what the *session* asked the
    # plan builder for; that a name becomes two argv elements is asserted against
    # the real plan in `test_offline_session`.
    monkeypatch.setattr(session_module, "build_launch_plan", recording_plan)
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])

    async def scenario() -> SessionRun:
        _launch, run = await asyncio.wait_for(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=0.2,
                exit_poll_s=0.01,
                world_save=save,
                world_name="prepared-world",
            ),
            10,
        )
        return run

    run = asyncio.run(scenario())

    overlay = session_overlay_path(run_root(tmp_path), SESSION_ID, GENERATION)
    seeded = overlay / "saves" / "prepared-world"
    assert (seeded / "level.dat").read_bytes() == b"a level.dat\n"
    assert (seeded / "region" / "r.0.0.mca").read_bytes() == b"region bytes\n"

    # The launch was asked for a client that enters that world, rather than the
    # seeded world and the launch being two unrelated things that both happened.
    assert asked == ["prepared-world"]

    # The name is the bytes as they were handed over, and the run document is
    # where a fact with no ledger event of its own lives.
    assert run.world_snapshot == {
        "level_name": "prepared-world",
        "digest": world_snapshot_digest(save),
        # The world's own settings, hashed apart from its terrain: a bundle needs to
        # name what a run started from, and a world with no server profile behind it
        # has `level.dat` instead of a server configuration.
        "settings_digest": settings_digest(save),
    }
    assert run.as_dict()["world_snapshot"] == run.world_snapshot
    assert all(
        row[0] != JOIN_OBSERVED for row in _ledger_rows(root / "kin" / "kin-01" / "kin.sqlite3")
    )


def test_a_session_with_no_world_records_no_world(tmp_path: Path, monkeypatch: Any) -> None:
    """Null rather than an empty object: a run that seeded nothing has no world to name."""

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])

    async def scenario() -> SessionRun:
        _launch, run = await asyncio.wait_for(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=0.2,
                exit_poll_s=0.01,
            ),
            10,
        )
        return run

    run = asyncio.run(scenario())

    assert run.world_snapshot is None
    assert run.as_dict()["world_snapshot"] is None
    overlay = session_overlay_path(run_root(tmp_path), SESSION_ID, GENERATION)
    assert not (overlay / "saves").exists()


def test_a_host_session_asks_the_client_to_publish_its_world(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The command is sent, and it asks for a port rather than naming one.

    Core cannot know which port is free on the host, and the answer comes back on the
    event channel; asking for a specific number would be choosing one it cannot check.
    The deadline is Core's own, in the same monotonic clock the envelope is stamped
    from, so the two sides mean the same instant by it.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    before = time.monotonic_ns()

    async def scenario() -> control_pb2.OpenLan:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
                open_lan=True,
                open_lan_timeout=30.0,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)

        frame = await _wait_for_control_message(control_reader, OPEN_LAN_TYPE)
        command = control_pb2.OpenLan.FromString(frame.payload)

        process.exited = True
        await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return command

    command = asyncio.run(scenario())

    # Zero means "let the operating system choose", and the answer carries where it
    # landed: the client's own getter reports what was asked for, not what was bound.
    assert command.port == 0
    assert command.generation == GENERATION
    assert command.request_id
    assert before < command.deadline_monotonic_ns <= before + 31_000_000_000


def test_a_session_that_was_not_asked_to_host_does_not_ask(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The negative control: hosting is an intent, not a side effect of having a world."""

    root = ready_data_root(tmp_path, monkeypatch)
    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(tmp_path), [])
    seen: list[str] = []

    async def scenario() -> None:
        running = asyncio.create_task(
            start_and_supervise(
                root=root,
                profile=PROFILE,
                java_executable=JAVA,
                session_id=SESSION_ID,
                generation=GENERATION,
                supervisor_factory=lambda _logs: supervisor,
                handshake_timeout=5.0,
                exit_poll_s=0.01,
            )
        )
        path = descriptor_path(tmp_path)
        await _wait_until(path.is_file)
        descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
        bridge = BridgeSession(
            kin_id=descriptor.kin_id,
            session_id=descriptor.session_id,
            generation=descriptor.generation,
            client_instance_id=descriptor.client_instance_id,
            bundle_digest=descriptor.bundle_digest,
            bridge_digest=descriptor.bridge_digest,
            minecraft_version="1.21.4",
            fabric_loader_version="0.16.9",
            launch_nonce=descriptor.launch_nonce,
            session_key=descriptor.session_key,
        )
        control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
        _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
        await write_frame(
            control_writer,
            envelope(
                bridge,
                BRIDGE_HELLO_TYPE,
                envelope_pb2.CHANNEL_CONTROL,
                1,
                hello(bridge).SerializeToString(deterministic=True),
            ),
        )
        await asyncio.wait_for(read_frame(control_reader), 5)
        seen.extend(await _control_types_after(control_reader, quiet_for=1.0))

        process.exited = True
        await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)

    asyncio.run(scenario())

    assert OPEN_LAN_TYPE not in seen


@dataclass
class _Held:
    """A live session, with the parts a test still has to drive.

    The scenario returns rather than finishes, because what the stop path is about
    happens after the lease is granted: the ask arrives, the answer is written, and
    then the client leaves.
    """

    process: LiveProcess
    running: asyncio.Task[tuple[SessionLaunch, SessionRun]]
    control_reader: asyncio.StreamReader
    control_writer: asyncio.StreamWriter
    event_writer: asyncio.StreamWriter
    database: Path
    bridge: BridgeSession
    sequence: int = 0

    async def observe(self, *, game_tick: int) -> None:
        """One recurring reading, as the Bridge sends them after the handshake."""

        self.sequence += 1
        message = observation_pb2.WorldObservation(
            generation=self.bridge.generation,
            game_tick=game_tick,
            self=observation_pb2.SelfState(
                health=20.0, max_health=20.0, food=20, saturation=5.0, alive=True
            ),
            inventory=observation_pb2.InventorySummary(
                revision=game_tick,
                stacks=[
                    observation_pb2.InventoryStack(slot=0, item_id="minecraft:oak_log", count=3)
                ],
            ),
        )
        await write_frame(
            self.event_writer,
            envelope(
                self.bridge,
                WORLD_OBSERVATION_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                self.sequence,
                message.SerializeToString(deterministic=True),
            ),
        )


async def _run_holding_the_input(root: Path, *, hold_forward: float | None = 30.0) -> _Held:
    """Walk a session to playable, and leave it there with the input in hand.

    The term is deliberately long: a lease that expired on its own would release with
    `TIMEOUT`, and a stop-request test reading that release would be testing a command
    nobody asked for.
    """

    process = LiveProcess()
    path = descriptor_path(root)
    supervisor = live_supervisor(process, path, [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"
    arguments: dict[str, Any] = {} if hold_forward is None else {"hold_forward": hold_forward}
    running = asyncio.create_task(
        start_and_supervise(
            root=root,
            profile=PROFILE,
            java_executable=JAVA,
            session_id=SESSION_ID,
            generation=GENERATION,
            supervisor_factory=lambda _logs: supervisor,
            handshake_timeout=5.0,
            exit_poll_s=0.01,
            server_profile=SERVER_PROFILE,
            **arguments,
        )
    )
    await _wait_until(path.is_file)
    descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
    bridge = BridgeSession(
        kin_id=descriptor.kin_id,
        session_id=descriptor.session_id,
        generation=descriptor.generation,
        client_instance_id=descriptor.client_instance_id,
        bundle_digest=descriptor.bundle_digest,
        bridge_digest=descriptor.bridge_digest,
        minecraft_version="1.21.4",
        fabric_loader_version="0.16.9",
        launch_nonce=descriptor.launch_nonce,
        session_key=descriptor.session_key,
    )
    control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
    _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
    await write_frame(
        control_writer,
        envelope(
            bridge,
            BRIDGE_HELLO_TYPE,
            envelope_pb2.CHANNEL_CONTROL,
            1,
            hello(bridge).SerializeToString(deterministic=True),
        ),
    )
    await asyncio.wait_for(read_frame(control_reader), 5)
    connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
    command = control_pb2.ConnectWorld.FromString(connect_frame.payload)
    for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
        await write_frame(
            event_writer,
            envelope(
                bridge,
                CONNECTION_LIFECYCLE_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                sequence,
                _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
            ),
        )
    await write_frame(
        event_writer,
        envelope(
            bridge,
            INITIAL_OBSERVATION_TYPE,
            envelope_pb2.CHANNEL_EVENT,
            len(CONNECTED_PHASES) + 1,
            first_snapshot(
                generation=bridge.generation, material=_material(root)
            ).SerializeToString(deterministic=True),
        ),
    )
    await _wait_until(lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database)))
    if hold_forward is not None:
        await _wait_for_control_message(control_reader, MOVE_INPUT_TYPE)
    return _Held(
        process=process,
        running=running,
        control_reader=control_reader,
        control_writer=control_writer,
        event_writer=event_writer,
        database=database,
        bridge=bridge,
        sequence=len(CONNECTED_PHASES) + 1,
    )


#: The parked plan's step window. Long on purpose: the fake Bridge never confirms
#: the look, so the step owns the whole span, and an ask answered inside it was
#: provably not queued behind the plan.
PARKED_STEP_SECONDS = 30.0


async def _run_with_a_parked_turn(root: Path) -> _Held:
    """Walk a session to a running plan whose single step is waiting on a reading.

    The same shape `_run_holding_the_input` has, with the plan in place of the
    hold: everything up to playable and the lease is the product's own path, and
    what is left running is a `turn_to` whose confirmation the fake Bridge never
    sends, so the step sits in its window until something interrupts it.
    """

    process = LiveProcess()
    path = descriptor_path(root)
    supervisor = live_supervisor(process, path, [])
    database = root / "kin" / "kin-01" / "kin.sqlite3"
    running = asyncio.create_task(
        start_and_supervise(
            root=root,
            profile=PROFILE,
            java_executable=JAVA,
            session_id=SESSION_ID,
            generation=GENERATION,
            supervisor_factory=lambda _logs: supervisor,
            handshake_timeout=5.0,
            exit_poll_s=0.01,
            server_profile=SERVER_PROFILE,
            skill_plan=SkillPlan(
                (SkillCall(name="turn_to", yaw_degrees=45.0, pitch_degrees=0.0),),
                source="parked-turn",
            ),
            skill_step_seconds=PARKED_STEP_SECONDS,
        )
    )
    await _wait_until(path.is_file)
    descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
    bridge = BridgeSession(
        kin_id=descriptor.kin_id,
        session_id=descriptor.session_id,
        generation=descriptor.generation,
        client_instance_id=descriptor.client_instance_id,
        bundle_digest=descriptor.bundle_digest,
        bridge_digest=descriptor.bridge_digest,
        minecraft_version="1.21.4",
        fabric_loader_version="0.16.9",
        launch_nonce=descriptor.launch_nonce,
        session_key=descriptor.session_key,
        # The plan's look needs an authorisation the fabricated profile's version
        # never carries: a session's offer is version-pinned, so the test stands in
        # for the 1.20.1 set both sides would negotiate (the monkeypatch in the
        # test pins the Core half of the same claim).
        capabilities=session_capabilities(MINECRAFT_1201_VERSION),
    )
    control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
    _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
    await write_frame(
        control_writer,
        envelope(
            bridge,
            BRIDGE_HELLO_TYPE,
            envelope_pb2.CHANNEL_CONTROL,
            1,
            hello(bridge).SerializeToString(deterministic=True),
        ),
    )
    await asyncio.wait_for(read_frame(control_reader), 5)
    connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
    command = control_pb2.ConnectWorld.FromString(connect_frame.payload)
    for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
        await write_frame(
            event_writer,
            envelope(
                bridge,
                CONNECTION_LIFECYCLE_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                sequence,
                _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
            ),
        )
    await write_frame(
        event_writer,
        envelope(
            bridge,
            INITIAL_OBSERVATION_TYPE,
            envelope_pb2.CHANNEL_EVENT,
            len(CONNECTED_PHASES) + 1,
            first_snapshot(
                generation=bridge.generation, material=_material(root)
            ).SerializeToString(deterministic=True),
        ),
    )
    await _wait_until(lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database)))
    # The aim went out: the plan is past its boundary checks and inside the step,
    # waiting for a reading that says its angle arrived — which the fake Bridge
    # never sends.
    await _wait_for_control_message(control_reader, AIM_INPUT_TYPE)
    return _Held(
        process=process,
        running=running,
        control_reader=control_reader,
        control_writer=control_writer,
        event_writer=event_writer,
        database=database,
        bridge=bridge,
        sequence=len(CONNECTED_PHASES) + 1,
    )


#: The one ask these tests make. A fixed id and address, so the receipt a test reads
#: back is the answer to this ask rather than to whatever a previous run left.
ASK_ID = "ask-1"


def _ask(runs: Path) -> StopRequest:
    """Write the ask the way `session stop` writes it, and hand back its address."""

    return write_request(
        runs,
        session_id=SESSION_ID,
        generation=GENERATION,
        pid=STUB_PID,
        request_id=ASK_ID,
        requested_at="2026-09-25T12:00:00Z",
    )


def _answer(runs: Path) -> StopReceipt | None:
    """The answer sitting in the run's directory, if the session wrote one."""

    request = read_request(runs, session_id=SESSION_ID, generation=GENERATION, pid=STUB_PID)
    return None if request is None else read_receipt(runs, request=request)


def test_a_mind_authored_craft_row_is_anchored_on_the_minds_own_call() -> None:
    """The ledger row for a mind-authored step takes its product from the call the
    mind resolved, not from a re-reading of the answer's vocabulary.

    Found live: the first two runs read `arguments["product_id"]` while the
    answerer's own word is `target_item`, so their craft rows carried no anchor
    and the goal recall stayed empty. The resolved call is the one truth both
    paths share.
    """

    from minekin_core.application.player_mind import MindDecisionKind, MindIntent
    from minekin_core.application.skill_plan import SkillCall, SkillPlan

    craft = MindIntent(
        kind=MindDecisionKind.INTENT,
        plan=SkillPlan(
            (
                SkillCall(
                    name="craft_take_result",
                    recipe_id="minecraft:oak_planks",
                    materials=(("minecraft:oak_log", 1),),
                    product_id="minecraft:oak_planks",
                ),
            ),
            source="test",
        ),
        reason="",
    )
    assert session_module._mind_step_product(craft) == "minecraft:oak_planks"  # pyright: ignore[reportPrivateUsage]

    walk = MindIntent(
        kind=MindDecisionKind.INTENT,
        plan=SkillPlan((SkillCall(name="turn_to"),), source="test"),
        reason="",
    )
    assert session_module._mind_step_product(walk) == ""  # pyright: ignore[reportPrivateUsage]

    hold = MindIntent(kind=MindDecisionKind.HOLD, plan=SkillPlan((), source="test"), reason="")
    assert session_module._mind_step_product(hold) == ""  # pyright: ignore[reportPrivateUsage]


def test_a_stop_request_releases_the_input_over_the_still_live_channel(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The product's stop order, in the one place that can prove it.

    The release the judge needs is the Bridge's own log line, and no unit test can
    write that. What this can prove is the half the two sealed failures were missing:
    that a session asked to stop sends the release *while its channel is still open*,
    answers the ask with a receipt naming it, and does not send it a second time on
    the way out. The frame is read from the fake Bridge before the client is retired —
    one that arrived after that would have had nobody left to receive it.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    runs = run_root(root)

    async def scenario() -> tuple[SessionRun, StopReceipt | None, str, Path]:
        held = await _run_holding_the_input(root)
        # Asked only once the lease is in hand: an ask that arrived before the run
        # had anything to give back would be answered `NOTHING_HELD`, which is the
        # other test below and not this one.
        request = _ask(runs)
        await _wait_until(lambda: read_receipt(runs, request=request) is not None)
        receipt = read_receipt(runs, request=request)
        frame = await _wait_for_control_message(held.control_reader, RELEASE_ALL_INPUTS_TYPE)
        reason = control_pb2.ReleaseAllInputs.FromString(frame.payload).reason_code
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run, receipt, reason, held.database

    run, receipt, reason, database = asyncio.run(scenario())

    assert receipt is not None
    assert receipt.release is StopRelease.SENT
    assert receipt.request_id == ASK_ID
    assert reason == "EXPLICIT"
    assert run.outcome is SessionOutcome.CLIENT_EXITED
    assert run.release_failed is False
    # Exactly one release in the ledger: the wind-down did not send it again.
    assert [
        payload["reason"] for kind, payload in _ledger_facts(database) if kind == INPUT_RELEASED
    ] == ["EXPLICIT"]


def test_a_stop_request_interrupts_a_running_plan_and_releases_over_the_live_channel(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The ask is answered while the plan is still running, not after it ends.

    This is the ordering the whole branch exists for: the release has to reach the
    Bridge before the stopper terminates the client, and a run that is mid-plan has
    its step's whole window left. An answer that arrived only once the plan
    finished would be the wind-down's release over a socket whose receiver the
    stopper already killed — the shape two sealed runs recorded as
    `input_release_failed`. So the plan is *interrupted*: its step ends on the ask
    with `INTERRUPTED`, not on its own 30-second window, and exactly one release
    goes out.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    runs = run_root(root)

    # The fabricated profile names 1.21.4, whose reviewed Bridge is offered the
    # baseline set only; a skill plan's look needs the set a 1.20.1 session
    # negotiates, so the Core half of the hello offer is pinned to that version's
    # table — the same claim `_run_with_a_parked_turn` pins on the Bridge half.
    def capabilities_for(_version: str) -> frozenset[str]:
        return session_capabilities(MINECRAFT_1201_VERSION)

    monkeypatch.setattr(bootstrap_module, "session_capabilities", capabilities_for)

    async def scenario() -> tuple[SessionRun, StopReceipt | None, list[str], Path]:
        held = await _run_with_a_parked_turn(root)
        request = _ask(runs)
        # The step owns a 30s window; the receipt arriving well inside it is what
        # says the ask was not queued behind the plan.
        await _wait_until(
            lambda: read_receipt(runs, request=request) is not None,
            what="the receipt for the ask",
            timeout=10.0,
        )
        receipt = read_receipt(runs, request=request)
        await _wait_for_control_message(held.control_reader, RELEASE_ALL_INPUTS_TYPE)
        # Nothing else may go out behind the release: a second one would be a
        # second answer to one ask, and a further look would be the interrupted
        # plan still driving a client the run is being taken away from. Heartbeats
        # share this channel and are the session's pulse, not a command.
        seen = await _control_types_after(held.control_reader)
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run, receipt, seen, held.database

    run, receipt, seen, database = asyncio.run(scenario())

    assert receipt is not None
    assert receipt.release is StopRelease.SENT
    assert [kind for kind in seen if kind != HEARTBEAT_TYPE] == []
    assert run.outcome is SessionOutcome.CLIENT_EXITED
    # The plan's step ended on the ask, with the ask's own name — not on its window.
    assert run.skill_stop == "turn_to"
    steps = run.skills
    assert [step["skill"] for step in steps] == ["turn_to"]
    assert steps[0]["result"] == "INTERRUPTED"
    assert steps[0]["reason"] == "SESSION_STOP_REQUESTED"
    # Exactly one release in the ledger: the wind-down did not send it again.
    assert [
        payload["reason"] for kind, payload in _ledger_facts(database) if kind == INPUT_RELEASED
    ] == ["EXPLICIT"]


def test_a_run_that_was_never_asked_still_releases_on_the_way_out(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The skip is scoped to the ask, not to the wind-down.

    A release at the end of a run is what every accepted bundle already carries, and
    the new branch must not become a reason for a run that was never stopped to leave
    the Bridge holding keys. Without this, "skip the resend" could quietly grow into
    "never resend".
    """

    root = ready_data_root(tmp_path, monkeypatch)

    async def scenario() -> tuple[SessionRun, Path]:
        held = await _run_holding_the_input(root)
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run, held.database

    run, database = asyncio.run(scenario())

    assert run.release_failed is False
    assert [
        payload["reason"] for kind, payload in _ledger_facts(database) if kind == INPUT_RELEASED
    ] == ["EXPLICIT"]
    # Nothing was asked, and nothing was answered.
    assert _answer(run_root(root)) is None


def test_the_lease_effect_lives_only_as_long_as_the_keys_can(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """§8 for the one effect whose replay is a keypress nobody asked for.

    Recovery's table marks `INPUT_LEASE` INVALIDATE — a replayed lease is a
    second set of keypresses — and that decision can only ever be reached if
    the intent is on the ledger *while the keys are down*: a crash that leaves
    the client holding input has to leave something for the next start to
    close. It is settled once the release has gone out and not before, because
    until then the honest answer to "may it still be held" is yes.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> tuple[SessionRun, list[tuple[str, str]]]:
        held = await _run_holding_the_input(root)
        # The move is on the wire (the helper waited for it), so this is the
        # ledger as it stands with the lease in the client's hands.
        while_held = _outbox_rows(held.database)
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run, while_held

    run, while_held = asyncio.run(scenario())

    assert ("INPUT_LEASE", "pending") in while_held
    # ...and the wind-down's release, having gone out, closed it: nothing about
    # those keys is left for the next start to replay or to invalidate.
    assert ("INPUT_LEASE", "completed") in _outbox_rows(database)
    assert run.outcome is SessionOutcome.CLIENT_EXITED


def _start_connect_scenario(
    root: Path,
    *,
    action_outcomes: ActionOutcomeRegistry | None = None,
) -> tuple[asyncio.Task[tuple[SessionLaunch, SessionRun]], LiveProcess, ProcessSupervisor]:
    """Start a session up to the point where its connect command is on the wire.

    Shared by the two connect-effect tests so the only difference between them is
    what the fake Bridge reports after the command: an attempt that concludes at
    the join, and one that ends before it.
    """

    process = LiveProcess()
    supervisor = live_supervisor(process, descriptor_path(root), [])
    running = asyncio.create_task(
        start_and_supervise(
            root=root,
            profile=PROFILE,
            java_executable=JAVA,
            session_id=SESSION_ID,
            generation=GENERATION,
            supervisor_factory=lambda _logs: supervisor,
            handshake_timeout=5.0,
            exit_poll_s=0.01,
            server_profile=SERVER_PROFILE,
            action_outcomes=action_outcomes,
        )
    )
    return running, process, supervisor


async def _connect_frame_reached(
    root: Path, running: asyncio.Task[tuple[SessionLaunch, SessionRun]]
) -> tuple[
    session_pb2.BridgeBootstrapDescriptor,
    BridgeSession,
    asyncio.StreamReader,
    asyncio.StreamWriter,
    asyncio.StreamWriter,
    control_pb2.ConnectWorld,
]:
    """Drive the handshake until the connect command is read off the control channel."""

    del running
    path = descriptor_path(root)
    await _wait_until(path.is_file)
    descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
    bridge = BridgeSession(
        kin_id=descriptor.kin_id,
        session_id=descriptor.session_id,
        generation=descriptor.generation,
        client_instance_id=descriptor.client_instance_id,
        bundle_digest=descriptor.bundle_digest,
        bridge_digest=descriptor.bridge_digest,
        minecraft_version="1.21.4",
        fabric_loader_version="0.16.9",
        launch_nonce=descriptor.launch_nonce,
        session_key=descriptor.session_key,
    )
    control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
    _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
    await write_frame(
        control_writer,
        envelope(
            bridge,
            BRIDGE_HELLO_TYPE,
            envelope_pb2.CHANNEL_CONTROL,
            1,
            hello(bridge).SerializeToString(deterministic=True),
        ),
    )
    await asyncio.wait_for(read_frame(control_reader), 5)
    connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
    command = control_pb2.ConnectWorld.FromString(connect_frame.payload)
    return descriptor, bridge, control_reader, control_writer, event_writer, command


def test_the_connect_attempt_is_an_effect_open_until_the_attempt_concludes(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """§8 for the connection: the intent is on the ledger before the command that
    carries it, stays open across progress reports, and closes when the attempt
    concludes.

    A crash mid-connect otherwise leaves nothing for the next start to close —
    and the generation the attempt belonged to is exactly what reconciliation
    names when it does.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> tuple[
        list[tuple[str, str]], list[tuple[str, str]], list[tuple[str, str]]
    ]:
        running, process, _supervisor = _start_connect_scenario(root)
        (
            _descriptor,
            bridge,
            _control_reader,
            control_writer,
            event_writer,
            command,
        ) = await _connect_frame_reached(root, running)
        # The command is on the wire, so the intent must already be on the ledger.
        in_flight = _outbox_rows(database)
        for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
                ),
            )
        await _wait_until(lambda: any(row[0] == JOIN_OBSERVED for row in _ledger_rows(database)))
        after_join_seen = _outbox_rows(database)
        await write_frame(
            event_writer,
            envelope(
                bridge,
                INITIAL_OBSERVATION_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 1,
                first_snapshot(
                    generation=bridge.generation, material=_material(root)
                ).SerializeToString(deterministic=True),
            ),
        )
        await _wait_until(
            lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database))
        )
        # The event is recorded first and the intent closes right after it, so the
        # conclusion to read is the outbox's own, not the event's arrival moment.
        await _wait_until(
            lambda: ("CONNECT_WORLD", "completed") in _outbox_rows(database),
            what="the connect effect to close at playable",
        )
        after_playable = _outbox_rows(database)
        process.exited = True
        _launch, run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        assert run.outcome is SessionOutcome.CLIENT_EXITED
        return in_flight, after_join_seen, after_playable

    in_flight, after_join_seen, after_playable = asyncio.run(scenario())

    assert ("CONNECT_WORLD", "pending") in in_flight
    # A progress report is not a conclusion: the attempt is still in flight after
    # the join is seen, so the intent is still open.
    assert ("CONNECT_WORLD", "pending") in after_join_seen
    # Playable is the attempt's own conclusion, and the item closes with it.
    assert ("CONNECT_WORLD", "completed") in after_playable


def test_a_connection_that_ends_closes_the_attempts_effect(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The attempt's conclusion includes the bad ones: a connection that ended has
    a result, so its intent is not left for the next start to close."""

    root = ready_data_root(tmp_path, monkeypatch)
    database = root / "kin" / "kin-01" / "kin.sqlite3"

    async def scenario() -> list[tuple[str, str]]:
        running, process, _supervisor = _start_connect_scenario(root)
        (
            _descriptor,
            bridge,
            _control_reader,
            control_writer,
            event_writer,
            command,
        ) = await _connect_frame_reached(root, running)
        for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
                ),
            )
        # The world goes away before the join ever became playable.
        await write_frame(
            event_writer,
            envelope(
                bridge,
                CONNECTION_LIFECYCLE_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 1,
                observation_pb2.ConnectionLifecycle(
                    generation=bridge.generation,
                    server_profile_id=command.server_profile_id,
                    server_profile_revision=command.server_profile_revision,
                    phase=observation_pb2.CONNECTION_PHASE_DISCONNECTED,
                    failure_reason=observation_pb2.ADMISSION_FAILURE_REASON_UNSPECIFIED,
                    terminal=True,
                ).SerializeToString(deterministic=True),
            ),
        )
        await _wait_until(
            lambda: any(row[0] == SESSION_INTERRUPTED for row in _ledger_rows(database))
        )
        # Same order as playable: the event lands first, the intent closes after it.
        await _wait_until(
            lambda: ("CONNECT_WORLD", "completed") in _outbox_rows(database),
            what="the connect effect to close at the failed attempt",
        )
        closed = _outbox_rows(database)
        process.exited = True
        _launch, _run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)
        return closed

    closed = asyncio.run(scenario())

    assert ("CONNECT_WORLD", "completed") in closed


def test_the_bridges_own_answer_for_an_action_lands_in_the_registry(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The wiring the refused press needed: a Bridge ActionResult for one action id
    becomes readable per-action, not just counted in aggregate.

    Found by reading: the runtime counted `action_status_counts` and nothing kept
    which action a status belonged to, so the skill that sent the swing could not
    learn its press had been refused.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    registry = ActionOutcomeRegistry()

    async def scenario() -> None:
        running, process, _supervisor = _start_connect_scenario(root, action_outcomes=registry)
        (
            _descriptor,
            bridge,
            _control_reader,
            control_writer,
            event_writer,
            command,
        ) = await _connect_frame_reached(root, running)
        for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
            await write_frame(
                event_writer,
                envelope(
                    bridge,
                    CONNECTION_LIFECYCLE_TYPE,
                    envelope_pb2.CHANNEL_EVENT,
                    sequence,
                    _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
                ),
            )
        await write_frame(
            event_writer,
            envelope(
                bridge,
                INITIAL_OBSERVATION_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 1,
                first_snapshot(
                    generation=bridge.generation, material=_material(root)
                ).SerializeToString(deterministic=True),
            ),
        )
        database = root / "kin" / "kin-01" / "kin.sqlite3"
        await _wait_until(
            lambda: any(row[0] == PLAYABLE_ESTABLISHED for row in _ledger_rows(database))
        )
        # The Bridge's own answer for one action: results are event-channel
        # reports (`_EVENT_TYPES`), which is where the runtime reads them.
        await write_frame(
            event_writer,
            envelope(
                bridge,
                ACTION_RESULT_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                len(CONNECTED_PHASES) + 2,
                control_pb2.ActionResult(
                    action_id="p" * 32,
                    generation=bridge.generation,
                    status=control_pb2.ACTION_STATUS_FAILED,
                    reason_code="MINE_TARGET_NOT_AIMED",
                ).SerializeToString(deterministic=True),
            ),
        )
        await _wait_until(
            lambda: registry.latest("p" * 32) == ("FAILED", "MINE_TARGET_NOT_AIMED"),
            what="the bridge's answer to land in the registry",
        )
        process.exited = True
        _launch, _run = await asyncio.wait_for(running, 10)
        await close_writers(control_writer, event_writer)

    asyncio.run(scenario())

    assert registry.refused("p" * 32, "MINE_TARGET_NOT_AIMED")


def test_a_session_holding_nothing_answers_that_instead_of_sending(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """`NOTHING_HELD` is an answer, and the stopper must not wait for a send.

    A run with no lease has no keys to give back, and the one thing the stopper needs
    to know is whether an answer is coming. Left unanswered it would sit out its
    deadline for a message that can never exist; answered, it stops and says so.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    runs = run_root(root)

    async def scenario() -> tuple[SessionRun, StopReceipt | None, list[str]]:
        held = await _run_holding_the_input(root, hold_forward=None)
        request = _ask(runs)
        await _wait_until(lambda: read_receipt(runs, request=request) is not None)
        receipt = read_receipt(runs, request=request)
        seen = await _control_types_after(held.control_reader)
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run, receipt, seen

    run, receipt, seen = asyncio.run(scenario())

    assert receipt is not None
    assert receipt.release is StopRelease.NOTHING_HELD
    assert RELEASE_ALL_INPUTS_TYPE not in seen
    assert run.outcome is SessionOutcome.CLIENT_EXITED
    assert run.release_failed is False


def test_a_release_the_channel_refuses_leaves_no_answer(tmp_path: Path, monkeypatch: Any) -> None:
    """No receipt for a release that never went out.

    The receipt is what licenses the terminate, so writing it before the send — or
    anyway, after the send fails — would let a stop report a confirmed release the
    Bridge never received. The failure has to land on the run document instead.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    runs = run_root(root)
    attempts: list[str] = []
    original = BridgeIpcHost.send_control

    async def refusing(self: BridgeIpcHost, message_type: str, message: Any) -> None:
        if message_type == RELEASE_ALL_INPUTS_TYPE:
            attempts.append(message_type)
            raise OSError("the channel went")
        await original(self, message_type, message)

    monkeypatch.setattr(BridgeIpcHost, "send_control", refusing)

    async def scenario() -> SessionRun:
        held = await _run_holding_the_input(root)
        _ask(runs)
        await _wait_until(lambda: bool(attempts))
        assert _answer(runs) is None
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run

    run = asyncio.run(scenario())

    assert attempts
    assert _answer(runs) is None
    assert run.release_failed is True
    # The release never reached the Bridge, so the lease's effect is left open
    # on purpose: whether those keys are still down is exactly the question the
    # next start's reconciliation has to answer.
    assert ("INPUT_LEASE", "pending") in _outbox_rows(root / "kin" / "kin-01" / "kin.sqlite3")


class _OperatorPause:
    """The managed job's pause as the run sees it: asked, acknowledged, lifted.

    The production object is `gateway.session_jobs._JobPause`; this one carries the same
    protocol and no job file, so the test reads the run's use of it rather than the
    Gateway's publication of it.
    """

    def __init__(self) -> None:
        # Asked before the session is playable on purpose: the lane that matters is the
        # one a pause requested while nothing is running yet must still reach.
        self._requested = True
        self.states: list[tuple[str, int]] = []

    @property
    def requested(self) -> bool:
        return self._requested

    def acknowledge(self, *, state: str, remaining_authorization_ms: int, reason: str = "") -> None:
        self.states.append((state, remaining_authorization_ms))

    def finished(self, *, reason: str = "") -> None:
        self._requested = False

    def resume(self) -> None:
        self._requested = False


async def _run_autonomous_session(root: Path, pause: _OperatorPause) -> _Held:
    """Walk a managed autonomous session to playable and let its first turn start."""

    process = LiveProcess()
    path = descriptor_path(root)
    supervisor = live_supervisor(process, path, [])
    running = asyncio.create_task(
        start_and_supervise(
            root=root,
            profile=PROFILE,
            java_executable=JAVA,
            session_id=SESSION_ID,
            generation=GENERATION,
            supervisor_factory=lambda _logs: supervisor,
            handshake_timeout=5.0,
            exit_poll_s=0.01,
            server_profile=SERVER_PROFILE,
            autonomous=AutonomousAsk(skills=SKILL_OFFER, step_budget=1, step_seconds=20.0),
            action_pause=pause,
            # An empty environment is the mind with no provider: the turn after a resume
            # ends at once on its own named stop, rather than driving a fake Bridge that
            # would never confirm a step.
            model_environment={},
            skill_step_seconds=5.0,
        )
    )
    await _wait_until(path.is_file)
    descriptor = session_pb2.BridgeBootstrapDescriptor.FromString(path.read_bytes())
    bridge = BridgeSession(
        kin_id=descriptor.kin_id,
        session_id=descriptor.session_id,
        generation=descriptor.generation,
        client_instance_id=descriptor.client_instance_id,
        bundle_digest=descriptor.bundle_digest,
        bridge_digest=descriptor.bridge_digest,
        minecraft_version="1.21.4",
        fabric_loader_version="0.16.9",
        launch_nonce=descriptor.launch_nonce,
        session_key=descriptor.session_key,
        # The offer an autonomous run needs is the 1.20.1 set; the fabricated profile's
        # 1.21.4 baseline cannot drive a step, and the test pins both halves the way
        # `_run_with_a_parked_turn` does.
        capabilities=session_capabilities(MINECRAFT_1201_VERSION),
    )
    control_reader, control_writer = await connect(descriptor, envelope_pb2.CHANNEL_CONTROL)
    _event_reader, event_writer = await connect(descriptor, envelope_pb2.CHANNEL_EVENT)
    await write_frame(
        control_writer,
        envelope(
            bridge,
            BRIDGE_HELLO_TYPE,
            envelope_pb2.CHANNEL_CONTROL,
            1,
            hello(bridge).SerializeToString(deterministic=True),
        ),
    )
    await asyncio.wait_for(read_frame(control_reader), 5)
    connect_frame = await _wait_for_control_message(control_reader, CONNECT_WORLD_TYPE)
    command = control_pb2.ConnectWorld.FromString(connect_frame.payload)
    for sequence, phase in enumerate(CONNECTED_PHASES, start=1):
        await write_frame(
            event_writer,
            envelope(
                bridge,
                CONNECTION_LIFECYCLE_TYPE,
                envelope_pb2.CHANNEL_EVENT,
                sequence,
                _lifecycle(bridge, command, phase).SerializeToString(deterministic=True),
            ),
        )
    await write_frame(
        event_writer,
        envelope(
            bridge,
            INITIAL_OBSERVATION_TYPE,
            envelope_pb2.CHANNEL_EVENT,
            len(CONNECTED_PHASES) + 1,
            first_snapshot(
                generation=bridge.generation, material=_material(root)
            ).SerializeToString(deterministic=True),
        ),
    )
    await _wait_until(
        lambda: any(
            row[0] == PLAYABLE_ESTABLISHED
            for row in _ledger_rows(root / "kin" / "kin-01" / "kin.sqlite3")
        )
    )
    return _Held(
        process=process,
        running=running,
        control_reader=control_reader,
        control_writer=control_writer,
        event_writer=event_writer,
        database=root / "kin" / "kin-01" / "kin.sqlite3",
        bridge=bridge,
        sequence=len(CONNECTED_PHASES) + 1,
    )


def test_a_pause_takes_the_lease_back_and_a_resume_returns_its_remaining_time(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """The pause contract over a live channel, not only at the loop's seam.

    The run is real: the same `start_and_supervise` a managed job calls, a fake Bridge on
    the other end of the same sockets, and the ledger the product writes. What is under
    test is the one thing the loop's own tests cannot see — that the lease is withdrawn
    with a release the Bridge actually receives, that the remaining authorisation is
    remembered and handed back as a new lease on the same generation, and that neither
    side of the pause spends a step of the operator's budget.
    """

    root = ready_data_root(tmp_path, monkeypatch)
    pause = _OperatorPause()

    # The Core half of the same 1.20.1 capability claim the fake Bridge makes above.
    def capabilities_for(_version: str) -> frozenset[str]:
        return session_capabilities(MINECRAFT_1201_VERSION)

    monkeypatch.setattr(bootstrap_module, "session_capabilities", capabilities_for)

    async def scenario() -> tuple[SessionRun, list[tuple[str, dict[str, Any]]], str]:
        held = await _run_autonomous_session(root, pause)
        database = held.database
        await _wait_until(
            lambda: any(kind == SESSION_PAUSED for kind, _source, _trust in _ledger_rows(database)),
            what="the pause the turn applied",
            timeout=10.0,
        )
        release = await _wait_for_control_message(held.control_reader, RELEASE_ALL_INPUTS_TYPE)
        reason = control_pb2.ReleaseAllInputs.FromString(release.payload).reason_code
        # The world speaks after the freeze; only then may the operator resume.
        await held.observe(game_tick=101)
        pause.resume()
        await _wait_until(
            lambda: any(
                kind == SESSION_RESUMED for kind, _source, _trust in _ledger_rows(database)
            ),
            what="the resume the turn applied",
            timeout=10.0,
        )
        await _wait_until(
            lambda: any(
                kind == AUTONOMOUS_RUN_HALTED for kind, _source, _trust in _ledger_rows(database)
            ),
            what="the turn's own ending",
            timeout=10.0,
        )
        held.process.exited = True
        _launch, run = await asyncio.wait_for(held.running, 10)
        await close_writers(held.control_writer, held.event_writer)
        return run, _ledger_facts(held.database), reason

    run, facts, release_reason = asyncio.run(scenario())

    assert run.outcome is SessionOutcome.CLIENT_EXITED
    # The pause's release went out over the still-open channel, for the operator's reason.
    assert release_reason == "EXPLICIT"

    paused = [payload for kind, payload in facts if kind == SESSION_PAUSED]
    resumed = [payload for kind, payload in facts if kind == SESSION_RESUMED]
    granted = [payload for kind, payload in facts if kind == INPUT_LEASE_GRANTED]
    halted = [payload for kind, payload in facts if kind == AUTONOMOUS_RUN_HALTED]

    assert len(paused) == 1
    assert paused[0]["boundary"] == "BETWEEN_STEPS"
    assert paused[0]["steps_completed"] == 0
    assert paused[0]["discarded_skill"] == ""
    assert 0 < paused[0]["remaining_authorization_ms"] <= 20_000
    assert paused[0]["released_lease_id"]

    assert len(resumed) == 1
    # The authorisation came back as a new lease: new id, new deadline, same generation.
    assert resumed[0]["lease_id"] != paused[0]["released_lease_id"]
    assert resumed[0]["deadline_monotonic_ns"] > 0
    # Both leases have the grant rows the run acted under; the pause is not a ghost lease.
    assert any(row["lease_id"] == paused[0]["released_lease_id"] for row in granted)
    assert any(row["lease_id"] == resumed[0]["lease_id"] for row in granted)

    # The pause was applied before the mind was asked anything, and the turn ended on its
    # own named stop rather than on a pause that never lifted.
    assert len(halted) == 1
    assert halted[0]["steps"] == 0

    # The pause's release and the wind-down's: the resumed lease was given back too.
    assert [payload["reason"] for kind, payload in facts if kind == INPUT_RELEASED] == [
        "EXPLICIT",
        "EXPLICIT",
    ]

    assert [state for state, _remaining in pause.states] == [
        PAUSE_STATE_PAUSED,
        PAUSE_STATE_RUNNING,
    ]
