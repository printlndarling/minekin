"""The goal the next managed launch would use, and where each setting came from.

The saved goal document is what the config page edits, but it is not
unconditionally what a launch reads: a name exported by the shell or written in
the local env file outranks it. The task page used to show the saved goal and
call it the next run's goal, and the memory page anchored goal history on it, so
an operator who set the goal in the environment saw two pages describing a goal
the Kin would not work toward. This module resolves the same three sources
through `launch_environment` and parses the merged names the way `mind_for_run`
does, so both reads can say what the run will use and which source supplied each
field.

It reads; it does not launch, write, or judge whether a goal is a good one. The
catalog boundary for an uncurated product still belongs to the read that projects
the plan.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from minekin_core.domain.errors import MinekinError
from minekin_core.domain.goal_spec import (
    GOAL_DIRECTION_VARIABLE,
    GOAL_PRODUCT_VARIABLE,
    GOAL_QUANTITY_VARIABLE,
    GOAL_SOURCE_ITEM_VARIABLE,
    Milestone,
    milestone_from_environment,
)
from minekin_core.domain.operator_config import launch_environment

#: The saved document's goal fields, paired with the environment name each fills.
_GOAL_FIELDS: Final = (
    ("goal_product_id", GOAL_PRODUCT_VARIABLE),
    ("goal_quantity", GOAL_QUANTITY_VARIABLE),
    ("goal_source_item_id", GOAL_SOURCE_ITEM_VARIABLE),
    ("goal_direction", GOAL_DIRECTION_VARIABLE),
)


@dataclass(frozen=True, slots=True)
class EffectiveGoal:
    """The milestone a launch would build, or the named reason it has none.

    At most one of the three errors is set. Each names a different fact: the env
    file could not be read, the saved document could not be read, or the values
    the two sources produced together were refused. None of them means "no goal
    was set"; that is `milestone is None` with all three empty.
    """

    milestone: Milestone | None
    fields_from_environment: tuple[str, ...] = ()
    environment_file_error: str | None = None
    saved_config_error: str | None = None
    goal_error: str | None = None

    @property
    def unreadable(self) -> bool:
        """Whether a launch would fail before it could use this goal."""

        return any((self.environment_file_error, self.saved_config_error, self.goal_error))


def effective_goal(root: Path, *, base: Mapping[str, str] | None = None) -> EffectiveGoal:
    """Resolve the goal a managed launch would use without starting one.

    `base` is the shell's mapping, defaulting to the process environment. The
    returned source list is per field because the three sources mix: an operator
    can name the product in the env file and leave the quantity in the saved
    document, and a page that said "the saved goal" would be wrong about the one
    field that matters most.
    """

    launch = launch_environment(root, base)
    if launch.error is not None:
        message = _message(launch.error)
        if launch.error_source == "environment_file":
            return EffectiveGoal(None, environment_file_error=message)
        return EffectiveGoal(None, saved_config_error=message)
    fields = tuple(
        field for field, name in _GOAL_FIELDS if launch.origin(name) in {"shell", "file"}
    )
    try:
        milestone = milestone_from_environment(launch.environment)
    except MinekinError as error:
        return EffectiveGoal(None, fields, goal_error=error.safe_message)
    return EffectiveGoal(milestone, fields)


def _message(error: MinekinError | OSError | UnicodeError) -> str:
    """The operator-facing sentence for a read failure, without a value we do not have."""

    return error.safe_message if isinstance(error, MinekinError) else str(error)
