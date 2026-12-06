"""What the Kin remembers, as bounded packets a panel can show without a retelling.

The materialized memories already have deterministic readers — unfinished
commitments from slice B, the beliefs of each account from slice C, the places
earlier runs concluded at, the steps recently tried for the saved goal, and the
lifecycle record of the last session — but until now only the mind consumed
them, one request at a time. An operator had no way to see what the Kin carries
between sessions. This read composes those packets for the Dashboard and adds no
judgment of its own: no summary, no inferred relationship, no "probably" row.

The honesty it must keep is the packets' own. Each carries its `status`,
`reading_rule` and omission counts, so an empty ledger reads as `not_retrieved`
rather than as "the Kin remembers nothing", and a belief stays labeled as the
Kin's own past conclusion rather than a fact about a player. Places are scoped to
the saved server target's profile name and keep the reader's own warning that a
profile is not a save key. Goal history is anchored on the saved goal's product,
and its anchor member separates "no goal saved" from "the saved document could
not be read". The last-session and goal-history packets exclude the run an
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
from typing import Any, Final, cast

from gateway import server_config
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
from minekin_core.domain.operator_config import load_operator_config

#: The read that shows the Kin's recorded intentions and its conclusions about people.
MEMORY_PATH: Final = "/api/v1/dashboard/memory"

SCHEMA: Final = "kin-dashboard-memory/1.0.0"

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


def saved_goal_anchor(root: Path) -> dict[str, str]:
    """The saved goal product this read anchors on, and whether it could be read.

    The product comes from the saved goal document the goal page projects, not
    from the environment of the Gateway process. A document that cannot be
    parsed is reported as `unreadable`, not as an empty anchor: "no goal was
    saved" and "the saved goal could not be read" are different facts, and the
    recall itself can only answer `no_anchor` for both.
    """

    base = {"kind": "saved_goal", "state": "unreadable", "productId": ""}
    try:
        config = load_operator_config(root)
    except (MinekinError, OSError):
        return base
    raw_fields = config.as_document()["fields"]
    assert isinstance(raw_fields, dict)  # the document's own shape; runtime guard
    fields = cast("dict[str, Any]", raw_fields)  # narrowed for the projection
    product = str(fields.get("goal_product_id", ""))
    if not product:
        return {**base, "state": "not_configured"}
    return {**base, "state": "configured", "productId": product}


def memory_read(root: Path, *, kin_selector: str | None, clock: Clock) -> dict[str, Any]:
    """The memory packets for the selected Kin, each bounded and self-describing.

    The readers share one ledger file and one kin id; none mutates it. Their
    packets are passed through whole so the panel reads the same `status`,
    `records_omitted_within_scan` and `skipped_unreadable` the mind would. The
    place packet is scoped with the saved target's profile name: an unsaved or
    unreadable target is `world_unknown`, and no coordinate is carried. Goal
    history is scoped with the saved goal's product; its anchor member says
    whether that document was configured or unreadable. The last-session packet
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
    anchor = saved_goal_anchor(root)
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
