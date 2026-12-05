"""What the Kin remembers, as bounded packets a panel can show without a retelling.

The two materialized memories already have deterministic readers — unfinished
commitments from slice B and the beliefs of each account from slice C — but until
now only the mind consumed them, one request at a time. An operator had no way to
see what the Kin carries between sessions. This read composes those two packets
for the Dashboard and adds no judgment of its own: no summary, no inferred
relationship, no "probably" row.

The honesty it must keep is the packets' own. Each carries its `status`,
`reading_rule` and omission counts, so an empty ledger reads as `not_retrieved`
rather than as "the Kin remembers nothing", and a belief stays labeled as the
Kin's own past conclusion rather than a fact about a player. Nothing here writes:
the memory surface is a view, and the writers remain the judging sites in Core.
It echoes no `csrfToken` because it has no write partner to guard — the same
reasoning as the recipe-coverage read.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

from gateway.readmodel import STALE_AFTER_MS
from minekin_core.adapters.sqlite.belief_history import read_recent_beliefs
from minekin_core.adapters.sqlite.commitment_history import read_unfinished_commitments
from minekin_core.application.ports.clock import Clock
from minekin_core.cli.session import database_for, select_kin

#: The read that shows the Kin's recorded intentions and its conclusions about people.
MEMORY_PATH: Final = "/api/v1/dashboard/memory"

SCHEMA: Final = "kin-dashboard-memory/1.0.0"


def memory_read(root: Path, *, kin_selector: str | None, clock: Clock) -> dict[str, Any]:
    """The two memory packets for the selected Kin, each bounded and self-describing.

    The readers share one ledger file and one kin id; neither mutates it. Their
    packets are passed through whole so the panel reads the same `status`,
    `records_omitted_within_scan` and `skipped_unreadable` the mind would.
    """

    kin_id = select_kin(root, kin_selector)
    database = database_for(root, kin_id)
    return {
        "schemaVersion": SCHEMA,
        "observedAt": clock.utc_now().isoformat(),
        "staleAfterMs": STALE_AFTER_MS,
        "commitments": read_unfinished_commitments(database, kin_id=str(kin_id)),
        "beliefs": read_recent_beliefs(database, kin_id=str(kin_id)),
    }
