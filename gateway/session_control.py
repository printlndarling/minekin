"""The third authorized Dashboard write, and the first control verb: stopping a Kin's session.

`docs/gateway-dashboard-readonly-contract-2026-09-28.md` froze the reads, and the two settings
writes (the identity rename, the operator-config save) were the only exceptions until the
whole-project goal's Phase D opened session control. The four verbs a panel needs are split by
what this process can honestly do. **Stop is this module's own verb**, and the reason is
architectural:

* **Stop needs no new machinery.** A running session is supervised by its own `session start`
  process, and it already reads a stop request from a file the whole product owns
  (`adapters/launcher/stop_request.py`): request and receipt JSON under the run root, addressed by
  session, generation and pid. `minekin_core.cli.session.stop_session` writes that request, waits
  (bounded) for the live client to release its inputs, and then terminates only a process whose
  identity it can prove from `/proc`. So the Gateway can ask a session to stop by calling that one
  function over the persisted markers — it does not spawn, own or hold the client's socket.

* **Stop reduces, never initiates.** It releases inputs and ends activity. It cannot connect to a
  server, call a model, or replay an action, so it does not touch the restart-safety rule that a
  saved goal must never reconnect or re-execute on its own. Start is the opposite — it launches a
  JVM and joins a world — and there is no detached supervisor for the Gateway to hand that to; a
  run must be hosted by the live process that owns the Bridge IPC loop. Pause and resume have no
  such premise: they belong to a session this process itself started and supervises
  (`gateway/session_jobs.py`), where the request is an in-process event the autonomous turn reads
  at its step boundary. They are not session states — the frozen state machine is unchanged and
  the ledger carries `SessionPaused`/`SessionResumed` instead.

**Start, pause and resume belong to the managed job.** `gateway/session_jobs.py` is a supervised,
bounded start owned by the Gateway process itself; pause and resume are that job's own control
facts rather than session states, so the frozen state machine is unchanged and the ledger carries
`SessionPaused`/`SessionResumed` instead. `ReadService.session` composes the job's surface onto
this module's read, appending the verbs the job can actually carry out and dropping the base
reasons above before anything is served. This module stays the stop-only surface its own tests
pin; the served composition is pinned by the HTTP cases in
`tests/unit/test_gateway_session_control.py`.

Ownership is the boundary that makes even stop safe to expose, and this layer does not weaken it:
`stop_session` terminates a pid only after proving it from its recorded argv digest, and reports a
process it cannot prove rather than killing it (a host that cannot read `/proc` proves nothing, so
it never force-terminates there and relies on the honored release). The Gateway never opens a
socket to the client or shells out; it calls one Core function and reports what came back, `blocked`
still spelled `blocked`.

The source/auth layering is not re-drawn here either: the same-origin, loopback, content-type and
CSRF checks live once in :func:`gateway.identity.authorize_write`, and the server's shared write
handler runs them before this module is reached.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

from gateway.identity import refusal
from gateway.readmodel import STALE_AFTER_MS
from gateway.session_jobs import SessionJobs
from minekin_core.application.ports.clock import Clock
from minekin_core.cli.session import stop_session
from minekin_core.cli.status import ObservedState, read_status

#: The read that shows whether a session can be stopped, and the writes that stop, pause
#: and resume it. Singular `/session`; the plural `/dashboard/sessions` stays a `404`
#: because this surface has one Kin.
SESSION_PATH: Final = "/api/v1/dashboard/session"
SESSION_STOP_PATH: Final = "/api/v1/dashboard/session/stop"
SESSION_PAUSE_PATH: Final = "/api/v1/dashboard/session/pause"
SESSION_RESUME_PATH: Final = "/api/v1/dashboard/session/resume"

#: A stop body is a confirmation flag; anything larger is noise.
MAX_STOP_BODY_BYTES: Final = 4096

SCHEMA: Final = "kin-dashboard-session/1.0.0"

#: The verbs this module itself offers, and the reasons the others are absent here. Kept as
#: data in the read so a panel renders the same boundary the server enforces, rather than a
#: button that a later POST would refuse. `ReadService.session` composes the managed start,
#: pause and resume onto this base, so the reasons below describe a bare stop-only surface.
_AVAILABLE_CONTROLS: Final = ("stop",)
_UNAVAILABLE_CONTROLS: Final = {
    "start": (
        "starting a session launches a client and joins a world; that must be hosted by the live "
        "`session start` process, which the read-only Gateway is not"
    ),
    "pause": (
        "pausing is offered only for an autonomous session this Gateway started; "
        "there is no managed session to pause"
    ),
    "resume": "resuming is offered only after a pause this Gateway applied",
}


def session_read(
    root: Path, *, kin_selector: str | None, clock: Clock, csrf_token: str
) -> dict[str, Any]:
    """The observed session state plus what this surface can actually do about it.

    `stopAllowed` mirrors the exact predicate the write enforces — a session that is not idle — so
    the panel enables the button for the same reason the server would act, not a poll that raced a
    launch. The state and the availability are derived from the same `read_status` call the rename
    form already trusts.
    """

    state = read_status(root, kin_selector=kin_selector).state
    return {
        "schemaVersion": SCHEMA,
        "state": state.value,
        "stopAllowed": state is not ObservedState.IDLE,
        "availableControls": list(_AVAILABLE_CONTROLS),
        "unavailableControls": dict(_UNAVAILABLE_CONTROLS),
        "csrfToken": csrf_token,
        "observedAt": clock.utc_now().isoformat(),
        "staleAfterMs": STALE_AFTER_MS,
    }


def stop_from_request(
    root: Path, *, kin_selector: str | None, body: Mapping[str, Any]
) -> tuple[int, dict[str, Any]]:
    """Stop the Kin's recorded clients, refusing anything that is not an explicit, live stop.

    The verb itself is Core's `stop_session`, so the ownership proof and the
    release-before-terminate ordering stay one definition whether a stop arrives from the CLI or
    a panel — this layer adds no termination logic of its own. A refused request never reaches
    Core, and an idle Kin is reported as `session_not_running` rather than run through a stop
    that would do nothing and read as a success. The origin/CSRF/content-type check has already
    run in `authorize_write`.
    """

    reason = _stop_body_reason(body)
    if reason:
        return refusal(400, "invalid_request", reason, schema=SCHEMA)

    state = read_status(root, kin_selector=kin_selector).state
    if state is ObservedState.IDLE:
        return refusal(
            409,
            "session_not_running",
            "this Kin has no running session to stop",
            schema=SCHEMA,
        )

    report = stop_session(root, kin_selector=kin_selector)
    return 200, {"schemaVersion": SCHEMA, "state": state.value, "report": report.as_dict()}


def pause_from_request(jobs: SessionJobs, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
    """Ask the managed autonomous session to pause at its next step boundary.

    A `202` means the request is in the job's hands, not that it has taken effect: the
    turn may be inside a step or a model call, and the applied fact is the job phase the
    worker publishes and the `SessionPaused` row it writes. An already paused or pausing
    job answers `202` again rather than racing the first request.
    """

    reason = _control_body_reason(body, "pausing")
    if reason:
        return refusal(400, "invalid_request", reason, schema=SCHEMA)
    pause = jobs.pause_document()
    if pause["state"] == "unavailable":
        return refusal(409, "session_pause_unavailable", pause["reason"], schema=SCHEMA)
    if pause["state"] in {"pausing", "paused"} or jobs.request_pause():
        return 202, {"schemaVersion": SCHEMA, "pause": jobs.pause_document()}
    return refusal(
        409,
        "session_pause_unavailable",
        "the managed session is not in a state that can be paused",
        schema=SCHEMA,
    )


def resume_from_request(jobs: SessionJobs, body: Mapping[str, Any]) -> tuple[int, dict[str, Any]]:
    """Ask a paused managed session to take its remaining authorisation back.

    A `202` is the request being read at the loop's next wait, not a granted lease: the
    `SessionResumed` row and the job phase carry the answer. A resume that fails its
    checks ends the run with `PAUSE_NOT_RESUMABLE` and the reason, which the job record
    reports rather than this response.
    """

    reason = _control_body_reason(body, "resuming")
    if reason:
        return refusal(400, "invalid_request", reason, schema=SCHEMA)
    pause = jobs.pause_document()
    if pause["state"] not in {"paused", "resuming"}:
        return refusal(
            409,
            "session_not_paused",
            "this session is not paused" if pause["state"] != "unavailable" else pause["reason"],
            schema=SCHEMA,
        )
    if jobs.request_resume():
        return 202, {"schemaVersion": SCHEMA, "pause": jobs.pause_document()}
    return refusal(409, "session_not_paused", "this session is not paused", schema=SCHEMA)


def _stop_body_reason(body: Mapping[str, Any]) -> str:
    """Why a stop body is not a well-formed confirmation, or the empty string when it is.

    Stopping is the first control verb on this surface, so it requires an explicit `confirm`: a
    stray POST, or a panel that fires on a keystroke, should not end a session. The check is
    deliberately the same explicit-confirmation shape the rename uses, so "act" always means a
    deliberate request rather than a side effect of reading.
    """

    return _control_body_reason(body, "stopping")


def _control_body_reason(body: Mapping[str, Any], verb: str) -> str:
    """The confirmation every control verb requires, spelled once for all three."""

    unknown = set(body) - {"confirm"}
    if unknown:
        return f"unexpected field(s): {', '.join(sorted(unknown))}"
    if body.get("confirm") is not True:
        return f"{verb} requires an explicit confirmation (confirm must be true)"
    return ""
