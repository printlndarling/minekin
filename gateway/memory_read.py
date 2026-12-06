"""What the Kin remembers, as bounded packets a panel can show without a retelling.

The materialized memories already have deterministic readers — unfinished
commitments from slice B, the beliefs of each account from slice C, the places
earlier runs concluded at, the steps recently tried for the goal a launch would
use, and the lifecycle record of the last session — but until now only the mind
consumed them, one request at a time. An operator had no way to see what the Kin carries
between sessions. This read composes those packets for the Dashboard and adds no
judgment of its own: no summary, no inferred relationship, no "probably" row.

The honesty it must keep is the packets' own. Each carries its `status`,
`reading_rule` and omission counts, so an empty ledger reads as `not_retrieved`
rather than as "the Kin remembers nothing", and a belief stays labeled as the
Kin's own past conclusion rather than a fact about a player. Places are scoped to
the saved server target's profile name and keep the reader's own warning that a
profile is not a save key. Goal history is anchored on the goal the next launch
would use, and its anchor member says whether the environment or the saved
document supplied that product, and separates "no goal saved" from "a goal was
set but cannot be read or used". The last-session and goal-history packets exclude the run an
observed live client belongs to: that run is the present, not the past. When the
host cannot prove a client alive, nothing is excluded, because hiding the newest
recorded run on a maybe is how the session whose input facts matter would go
unreported. Nothing here writes: the memory surface is a view, and the writers
remain the judging sites in Core. It echoes no `csrfToken` because it has no
write partner to guard — the same reasoning as the recipe-coverage read.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any, Final

from gateway import server_config
from gateway.effective_goal import effective_goal
from gateway.readmodel import STALE_AFTER_MS
from minekin_core.adapters.launcher.orphans import Liveness
from minekin_core.adapters.sqlite.belief_history import read_recent_beliefs
from minekin_core.adapters.sqlite.commitment_history import read_unfinished_commitments
from minekin_core.adapters.sqlite.connection import connect_reader
from minekin_core.adapters.sqlite.goal_history import recall_goal_history
from minekin_core.adapters.sqlite.place_history import recall_place_history
from minekin_core.adapters.sqlite.session_history import read_last_session
from minekin_core.application.ports.clock import Clock
from minekin_core.cli.session import database_for, select_kin
from minekin_core.cli.status import StatusReport, read_status
from minekin_core.domain.errors import MinekinError

#: The read that shows the Kin's recorded intentions and its conclusions about people.
MEMORY_PATH: Final = "/api/v1/dashboard/memory"

SCHEMA: Final = "kin-dashboard-memory/1.1.0"

#: The same reference shape every ledger reader admits, so a malformed column
#: cannot become an exclusion the reader would then trust.
_RUN_ID: Final = re.compile(r"[A-Za-z0-9_-]{1,128}")


def active_run_id(database: Path, *, kin_id: str, status: StatusReport) -> str:
    """The run an observed-live client belongs to, or empty when none can be named.

    `read_status` reads the client's session id from the launch overlay; the
    ledger knows which run wrote rows under that session. Only a Core-attributed
    row may answer: a row from another writer cannot hide a session record. A
    client the host cannot prove alive (`UNRESOLVED`, `GONE`) excludes nothing;
    the newest recorded run then stays visible, including the one whose input
    facts may be exactly what the operator needs.
    """

    alive = {client.session_id for client in status.clients if client.liveness is Liveness.ALIVE}
    if not alive or not database.is_file():
        return ""
    placeholders = ",".join("?" for _ in alive)
    try:
        connection = connect_reader(database)
        try:
            row = connection.execute(
                "SELECT run_id FROM event WHERE kin_id=? AND session_id IN ("
                + placeholders
                + ") AND source='CORE' AND trust_class='CORE' ORDER BY position DESC LIMIT 1",
                (kin_id, *sorted(alive)),
            ).fetchone()
        finally:
            connection.close()
    except (sqlite3.Error, MinekinError, OSError):
        return ""
    if row is None:
        return ""
    run_id = row["run_id"]
    return run_id if isinstance(run_id, str) and _RUN_ID.fullmatch(run_id) else ""


def launch_goal_anchor(root: Path) -> dict[str, str]:
    """The goal product this read searches for, and where the next launch would get it.

    The product is the one a managed launch would use, not merely the one the
    saved document names: the shell and the env file outrank the document there,
    so the same resolution has to answer here or this page would search for a
    goal the run will not pursue. `source` says whether the environment or the
    saved document supplied it. A document or env file that cannot be read, and
    values a launch would refuse, read as `unreadable`: "no goal was set" and "a
    goal was set but cannot be used" are different facts, and the recall itself
    can only answer `no_anchor` for both.
    """

    goal = effective_goal(root)
    if goal.milestone is None:
        state = "unreadable" if goal.unreadable else "not_configured"
        return {"kind": "launch_goal", "state": state, "productId": "", "source": "none"}
    source = "environment" if "goal_product_id" in goal.fields_from_environment else "config"
    return {
        "kind": "launch_goal",
        "state": "configured",
        "productId": goal.milestone.product_id,
        "source": source,
    }


def memory_read(root: Path, *, kin_selector: str | None, clock: Clock) -> dict[str, Any]:
    """The memory packets for the selected Kin, each bounded and self-describing.

    The readers share one ledger file and one kin id; none mutates it. Their
    packets are passed through whole so the panel reads the same `status`,
    `records_omitted_within_scan` and `skipped_unreadable` the mind would. The
    place packet is scoped with the saved target's profile name: an unsaved or
    unreadable target is `world_unknown`, and no coordinate is carried. Goal
    history is scoped with the goal the next launch would use; its anchor member
    says whether the environment or the saved document supplied that product, or
    why no product can be named. The last-session packet
    keeps the reader's lifecycle record only; its skill experiences member would
    duplicate the identity read's own projection. The one `activeRunExcluded`
    flag covers both packets, because one proven run is what both subtract.
    """

    kin_id = select_kin(root, kin_selector)
    database = database_for(root, kin_id)
    try:
        status = read_status(root, kin_selector=kin_selector)
    except (MinekinError, OSError):
        status = None
    excluded = "" if status is None else active_run_id(database, kin_id=str(kin_id), status=status)
    last_session = read_last_session(
        database,
        kin_id=str(kin_id),
        exclude_run_id=excluded,
        current_server_profile_id=server_config.saved_profile_id(root),
    )
    last_session.pop("skill_experiences", None)
    anchor = launch_goal_anchor(root)
    return {
        "schemaVersion": SCHEMA,
        "observedAt": clock.utc_now().isoformat(),
        "staleAfterMs": STALE_AFTER_MS,
        "commitments": read_unfinished_commitments(database, kin_id=str(kin_id)),
        "beliefs": read_recent_beliefs(database, kin_id=str(kin_id)),
        "places": recall_place_history(
            database,
            kin_id=str(kin_id),
            current_server_profile_id=server_config.saved_profile_id(root),
        ),
        "goalAnchor": anchor,
        "goalHistory": recall_goal_history(
            database,
            kin_id=str(kin_id),
            product_id=anchor["productId"],
            exclude_run_id=excluded,
        ),
        "lastSession": last_session,
        "activeRunExcluded": bool(excluded),
    }
