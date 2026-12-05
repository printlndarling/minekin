"""Owned, bounded background sessions; reads never restart a saved job."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, BinaryIO, cast

from gateway import server_config
from gateway.identity import refusal
from minekin_core.adapters.system.clock import SystemClock
from minekin_core.application.autonomous_play import (
    MAX_STEP_BUDGET,
    PAUSE_STATE_PAUSED,
    AutonomousAsk,
)
from minekin_core.application.player_mind import SKILL_OFFER
from minekin_core.cli.auto_session import prepare_auto_bundle_start
from minekin_core.cli.init import run_root
from minekin_core.cli.session import select_kin, start_and_supervise, stop_session
from minekin_core.cli.status import ObservedState, read_status
from minekin_core.config import forwarded_environment, java_executable, load_local_environment
from minekin_core.domain.decision_policy import (
    DECISION_POLICY_VARIABLE,
    KNOWN_POLICIES,
    decision_policy_from_environment,
)
from minekin_core.domain.errors import MinekinError
from minekin_core.domain.model_access import model_config
from minekin_core.domain.operator_config import apply_operator_config, load_operator_config

START_PATH = "/api/v1/dashboard/session/start"
JOB_PATH = "/api/v1/dashboard/session/job"
SCHEMA = "kin-dashboard-session-job/1.0.0"
#: `paused` is active, not an ending: the supervisor is alive, the duration clock still
#: runs and a stop request still reaches the session through the same file.
ACTIVE = {"preparing", "supervising", "stopping", "paused"}


class StartCancelled(Exception):
    def __init__(self, reason: str = "START_CANCELLED") -> None:
        self.reason = reason
        super().__init__(reason)


class _JobPause:
    """One managed job's pause, shared by the HTTP thread that asks and the worker that obeys.

    The request is an event rather than a job-file write: the worker is the only writer of
    the record, and a pause that had not taken effect yet must not read as one that had.
    The two timestamps are the answer to "asked when, applied when"; the applied one is
    written by the worker at the boundary the turn actually reached.
    """

    def __init__(self, publish: Callable[[str, int], None]) -> None:
        self._publish = publish
        self._clock = SystemClock()
        self._requested = threading.Event()
        self._requested_at = ""
        self._applied_at = ""
        self._done = False

    @property
    def requested(self) -> bool:
        return self._requested.is_set() and not self._done

    @property
    def requested_at(self) -> str:
        return self._requested_at

    @property
    def applied_at(self) -> str:
        return self._applied_at

    def request(self) -> bool:
        if self._done:
            return False
        if not self._requested.is_set():
            self._requested_at = self._clock.utc_now().isoformat()
        self._requested.set()
        return True

    def resume(self) -> bool:
        if self._done:
            return False
        self._requested.clear()
        return True

    def acknowledge(self, *, state: str, remaining_authorization_ms: int, reason: str = "") -> None:
        if self._done:
            return
        if state == PAUSE_STATE_PAUSED:
            self._applied_at = self._clock.utc_now().isoformat()
        self._publish(state, remaining_authorization_ms)

    def finished(self, *, reason: str = "") -> None:
        self._done = True
        self._requested.clear()


def _lock(path: Path) -> BinaryIO | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt

            if path.stat().st_size == 0:
                handle.write(b"0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _pause_unavailable(reason: str) -> dict[str, Any]:
    return {"state": "unavailable", "reason": reason, "requestedAt": "", "appliedAt": ""}


def _pause_state(state: str, requested_at: str, applied_at: str) -> dict[str, Any]:
    return {"state": state, "reason": "", "requestedAt": requested_at, "appliedAt": applied_at}


class SessionJobs:
    def __init__(self, root: Path, kin_selector: str | None) -> None:
        self.root = root
        self.kin_selector = kin_selector
        self._guard = threading.Lock()
        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._pause: _JobPause | None = None

    def _directory(self) -> Path:
        return run_root(self.root, select_kin(self.root, self.kin_selector)) / "dashboard-jobs"

    def read(self) -> dict[str, Any]:
        directory = self._directory()
        last = directory / "latest.json"
        if not last.exists():
            return {"schemaVersion": SCHEMA, "job": None}
        try:
            raw = json.loads(last.read_bytes())
            if not isinstance(raw, dict):
                raise ValueError("Invalid job record")
            job = cast(dict[str, Any], raw)
            if job.get("schemaVersion") != SCHEMA:
                raise ValueError("Invalid job record")
            if job.get("phase") in ACTIVE:
                lease = _lock(directory / "owner.lock")
                if lease is not None:
                    lease.close()
                    job = {**job, "phase": "interrupted", "reason": "SUPERVISOR_NOT_RUNNING"}
                elif (directory / f"{job.get('jobId')}.cancel").exists():
                    job = {**job, "phase": "stopping"}
            return {"schemaVersion": SCHEMA, "job": job}
        except (ValueError, OSError):
            return {"schemaVersion": SCHEMA, "job": None, "error": "JOB_RECORD_UNREADABLE"}

    def start(self, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
        required = {
            "confirm",
            "serverRevision",
            "allowRemote",
            "maxDownloadBytes",
            "durationSeconds",
            "autonomousSteps",
        }
        if (
            set(body) != required
            or body.get("confirm") is not True
            or not isinstance(body.get("allowRemote"), bool)
        ):
            return refusal(
                400, "invalid_request", "An explicit bounded start is required.", schema=SCHEMA
            )
        for name, upper in [
            ("maxDownloadBytes", 2_147_483_648),
            ("durationSeconds", 3600),
            ("autonomousSteps", MAX_STEP_BUDGET),
        ]:
            value = body[name]
            minimum = 1 if name == "durationSeconds" else 0
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not minimum <= value <= upper
            ):
                return refusal(
                    400,
                    "invalid_request",
                    f"{name} must be an integer in {minimum}..{upper}.",
                    schema=SCHEMA,
                )
        with self._guard:
            if self._thread is not None and self._thread.is_alive():
                return refusal(
                    409, "session_job_active", "A managed job is already active.", schema=SCHEMA
                )
            if (
                read_status(self.root, kin_selector=self.kin_selector).state
                is not ObservedState.IDLE
            ):
                return refusal(
                    409,
                    "session_not_idle",
                    "Stop or resolve the existing client first.",
                    schema=SCHEMA,
                )
            # Same target consent/revision gates as the probe, before a worker or JVM exists.
            status, probe = server_config.probe_from_request(
                self.root,
                body={
                    "revision": body["serverRevision"],
                    "confirm": True,
                    "allowRemote": body["allowRemote"],
                },
            )
            if status != 200:
                return status, probe
            if probe["supportStatus"] != "RESOLVED":
                return refusal(
                    409,
                    "server_not_supported",
                    "No reviewed client matches this target and platform.",
                    schema=SCHEMA,
                )
            profile = server_config.profile_snapshot(
                self.root,
                probe["fields"],
                probe["revision"],
                minecraft_version=probe["minecraftVersion"],
            )
            env = dict(os.environ)
            load_local_environment(env)
            # The name already in the captured environment -- exported by the shell or read
            # from the env file -- outranks the saved document, the same precedence
            # `apply_operator_config` applies below. Recorded only as its source word.
            policy_from_environment = DECISION_POLICY_VARIABLE in env
            applied = apply_operator_config(load_operator_config(self.root), env)
            # Validate the captured configuration without changing Gateway's process environment.
            model_config(env)
            try:
                captured_policy = decision_policy_from_environment(env)
            except ValueError:
                # A misspelled policy is refused by name here -- before a worker exists, before
                # any bundle preparation, and long before a JVM could fail generically.
                return refusal(
                    400,
                    "invalid_decision_policy",
                    f"{DECISION_POLICY_VARIABLE} must be one of: "
                    f"{', '.join(sorted(KNOWN_POLICIES))}",
                    schema=SCHEMA,
                )
            policy_source = (
                "environment"
                if policy_from_environment
                else ("config" if DECISION_POLICY_VARIABLE in applied else "default")
            )
            java = java_executable(env)
            directory = self._directory()
            lease = _lock(directory / "owner.lock")
            if lease is None:
                return refusal(
                    409,
                    "session_job_active",
                    "Another Gateway owns this Kin's managed job.",
                    schema=SCHEMA,
                )
            job_id = uuid.uuid4().hex
            job: dict[str, Any] = {
                "schemaVersion": SCHEMA,
                "jobId": job_id,
                "supervisorPid": os.getpid(),
                "phase": "preparing",
                "reason": "",
                "serverRevision": probe["revision"],
                "fields": probe["fields"],
                # The mode this launch will actually run, captured and validated at the start
                # boundary: environment (shell/env file) > saved document > model default.
                # A fact about this job only -- old records carry neither key, and the read
                # side must not fill them from the latest configuration.
                "decisionPolicy": captured_policy.value,
                "decisionPolicySource": policy_source,
                "autonomousSteps": body["autonomousSteps"],
                "durationSeconds": body["durationSeconds"],
                "installed": 0,
                "total": 0,
                "outcome": None,
                "inputReleaseFailed": None,
            }
            self._cancel.clear()
            self._pause = _JobPause(
                publish=lambda state, remaining_ms: self._pause_published(
                    directory, job, state, remaining_ms
                )
            )
            try:
                self._publish(directory, job)
                self._thread = threading.Thread(
                    target=self._run,
                    args=(directory, lease, job, profile, java, env, dict(body), self._pause),
                    name=f"minekin-session-{job_id}",
                    daemon=False,
                )
                self._thread.start()
            except BaseException:
                lease.close()
                raise
            return 202, {"schemaVersion": SCHEMA, "jobId": job_id, "phase": "preparing"}

    def _pause_published(
        self, directory: Path, job: dict[str, Any], state: str, remaining_ms: int
    ) -> None:
        """The worker reached a boundary: publish the phase the pause actually reached."""

        job["phase"] = "paused" if state == PAUSE_STATE_PAUSED else "supervising"
        job["pauseRemainingAuthorizationMs"] = remaining_ms
        self._publish(directory, job)

    @staticmethod
    def _publish(directory: Path, job: dict[str, Any]) -> None:
        payload = json.dumps(job, separators=(",", ":")).encode()
        for name in (f"{job['jobId']}.json", "latest.json"):
            temporary = directory / f".{name}.{uuid.uuid4().hex}.tmp"
            temporary.write_bytes(payload)
            for attempt in range(11):
                try:
                    temporary.replace(directory / name)
                    break
                except PermissionError as error:
                    # Windows readers can momentarily deny a rename while holding the
                    # old file. Retry only sharing/access violations, with a small bound.
                    if getattr(error, "winerror", None) not in {5, 32, 33} or attempt == 10:
                        raise
                    time.sleep(0.01)

    def request_stop(self) -> bool:
        record = self.read().get("job")
        if record is None or record.get("phase") not in ACTIVE:
            return False
        # A shared cancellation request also reaches a worker owned by another Gateway.
        job_id = record.get("jobId", "")
        if (
            not isinstance(job_id, str)
            or len(job_id) != 32
            or any(c not in "0123456789abcdef" for c in job_id)
        ):
            return False
        (self._directory() / f"{job_id}.cancel").write_text("stop", encoding="ascii")
        self._cancel.set()
        return True

    def pause_document(self) -> dict[str, Any]:
        """What the session read says about pausing this job, in the states a pause has.

        `pausing` and `resuming` are the waits: the operator has asked and the turn has
        not reached a boundary yet, so the panel can show a wait rather than a result.
        `unavailable` always carries the reason, because a verb this process cannot carry
        out must not be rendered as one it merely has not gotten to.
        """

        record = self.read().get("job")
        control = self._pause
        if record is None:
            return _pause_unavailable("NO_MANAGED_SESSION")
        steps = record.get("autonomousSteps", 0)
        if not isinstance(steps, int) or isinstance(steps, bool) or steps <= 0:
            return _pause_unavailable("NO_AUTONOMOUS_STEPS")
        phase = record.get("phase")
        if phase == "interrupted":
            return _pause_unavailable(str(record.get("reason") or "SUPERVISOR_NOT_RUNNING"))
        if phase not in ACTIVE:
            return _pause_unavailable("SESSION_NOT_ACTIVE")
        if control is None:
            # The owner lock is held by a Gateway that is not this one.
            return _pause_unavailable("NO_PAUSE_CHANNEL")
        if phase == "preparing":
            return _pause_unavailable("SESSION_PREPARING")
        if phase == "stopping":
            return _pause_unavailable("SESSION_STOPPING")
        if phase == "paused":
            if control.requested:
                return _pause_state("paused", control.requested_at, control.applied_at)
            return _pause_state("resuming", control.requested_at, control.applied_at)
        if control.requested:
            return _pause_state("pausing", control.requested_at, "")
        return _pause_state("running", "", "")

    def request_pause(self) -> bool:
        control = self._pause
        if control is None:
            return False
        state = self.pause_document()["state"]
        if state not in {"running", "pausing", "paused"}:
            return False
        return control.request()

    def request_resume(self) -> bool:
        control = self._pause
        if control is None:
            return False
        if self.pause_document()["state"] not in {"paused", "resuming"}:
            return False
        return control.resume()

    def _run(
        self,
        directory: Path,
        lease: BinaryIO,
        job: dict[str, Any],
        profile: Path,
        java: Path,
        env: dict[str, str],
        body: dict[str, Any],
        job_pause: _JobPause,
    ) -> None:
        deadline = time.monotonic() + body["durationSeconds"]
        done = threading.Event()
        session_id = uuid.uuid4().hex
        job["sessionId"] = session_id
        stop_cause: list[str] = []

        def owns_client() -> bool:
            return any(
                client.session_id == session_id
                for client in read_status(self.root, kin_selector=self.kin_selector).clients
                if client.liveness.value in {"ALIVE", "UNKNOWN"}
            )

        def check() -> None:
            if self._cancel.is_set() or (directory / f"{job['jobId']}.cancel").exists():
                raise StartCancelled()
            if time.monotonic() >= deadline:
                raise StartCancelled("RUN_DURATION_EXPIRED")

        def progress(completed: int, total: int) -> None:
            check()
            job.update(installed=completed, total=total)
            self._publish(directory, job)

        def stop_when_requested() -> None:
            while not done.wait(0.2):
                try:
                    check()
                except StartCancelled as cancelled:
                    if owns_client():
                        stop_cause.append(cancelled.reason)
                        stop_session(self.root, kin_selector=self.kin_selector)
                        return

        stopper = threading.Thread(
            target=stop_when_requested, name="minekin-job-stop", daemon=False
        )
        try:
            self._publish(directory, job)
            check()
            decision = prepare_auto_bundle_start(
                registry_path=server_config.REGISTRY_PATH,
                server_profile=profile,
                run_root=run_root(self.root, select_kin(self.root, self.kin_selector)),
                max_bytes=body["maxDownloadBytes"] or None,
                on_progress=progress,
            )
            check()
            job.update(
                phase="supervising",
                installed=decision.installed,
                total=decision.installed + decision.reused,
            )
            self._publish(directory, job)
            config = model_config(env)
            ask = (
                None
                if body["autonomousSteps"] == 0
                else AutonomousAsk(
                    skills=SKILL_OFFER,
                    step_budget=body["autonomousSteps"],
                    step_seconds=20,
                    decision_seconds=config.timeout_ms / 1000,
                )
            )
            stopper.start()
            launch, result = asyncio.run(
                start_and_supervise(
                    root=self.root,
                    profile=decision.recipe,
                    java_executable=java,
                    session_id=session_id,
                    generation=1,
                    kin_selector=self.kin_selector,
                    forward_environment=forwarded_environment(env),
                    server_profile=profile,
                    handshake_timeout=90,
                    autonomous=ask,
                    action_pause=job_pause if ask is not None else None,
                    before_client_launch=check,
                    model_environment=env,
                )
            )
            normal = result.outcome.value == "STOPPED_ON_REQUEST" or (
                result.outcome.value == "CLIENT_EXITED" and result.client_exit_code == 0
            )
            job.update(
                phase="ended" if normal else "failed",
                reason=stop_cause[0] if stop_cause else "" if normal else result.outcome.value,
                outcome=result.outcome.value,
                inputReleaseFailed=result.as_dict()["input_release_failed"],
                sessionId=launch.session_id,
                runId=launch.run_id,
                bridgeLostReason=result.as_dict()["bridge_lost_reason"],
                clientExitCode=result.client_exit_code,
            )
        except StartCancelled as cancelled:
            job.update(phase="ended", reason=cancelled.reason)
        except MinekinError as error:
            job.update(phase="failed", reason=error.category.value)
        except Exception:
            # No provider prose, arbitrary exception text, paths or environment in the API.
            job.update(phase="failed", reason="SESSION_JOB_FAILED")
        finally:
            done.set()
            # A pause asked for while the run was ending dies with the run: the record
            # below is the last word, and a request that outlived it would make the next
            # read claim a pause this job never reached.
            job_pause.finished()
            if stopper.ident is not None:
                stopper.join(timeout=15)
            try:
                if owns_client():
                    report = stop_session(self.root, kin_selector=self.kin_selector)
                    if report.as_dict()["status"] == "blocked":
                        job.update(phase="failed", reason="STOP_UNRESOLVED")
                self._publish(directory, job)
            finally:
                lease.close()

    def close(self) -> None:
        self._cancel.set()
        if self._thread is not None:
            self._thread.join(timeout=30)
