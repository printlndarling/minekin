"""The goal a managed launch would use, resolved the way the launch resolves it.

The saved document is what the config page edits, but a name in the shell or the
local env file outranks it. These tests pin that order and the source each goal
field came from, because the task and memory pages now say both. They also pin
the three different reasons a goal can be absent: none was set, the env file
could not be read, and the merged values were refused. A page that collapsed
those into an empty state would tell an operator to set a goal when the real
problem is a setting that a launch would refuse.
"""

from __future__ import annotations

from pathlib import Path

from gateway.effective_goal import effective_goal
from minekin_core.domain.goal_spec import (
    GOAL_PRODUCT_VARIABLE,
    GOAL_QUANTITY_VARIABLE,
)
from minekin_core.domain.operator_config import OperatorConfig, config_path, save_operator_config

TABLE = "minecraft:crafting_table"
PICKAXE = "minecraft:wooden_pickaxe"


def _env_file(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "launch.env"
    path.write_text(body, encoding="utf-8")
    return path


def test_the_saved_goal_is_used_when_neither_environment_names_one(tmp_path: Path) -> None:
    save_operator_config(tmp_path, OperatorConfig(goal_product_id=TABLE, goal_quantity=2))

    goal = effective_goal(tmp_path, base={})

    assert goal.milestone is not None
    assert goal.milestone.product_id == TABLE
    assert goal.milestone.quantity == 2
    assert goal.fields_from_environment == ()
    assert goal.environment_file_error is None
    assert goal.saved_config_error is None
    assert goal.goal_error is None
    assert goal.unreadable is False


def test_the_env_file_outranks_the_saved_goal_and_says_which_field_it_changed(
    tmp_path: Path,
) -> None:
    save_operator_config(tmp_path, OperatorConfig(goal_product_id=TABLE, goal_quantity=2))
    path = _env_file(tmp_path, f"{GOAL_PRODUCT_VARIABLE}={PICKAXE}\n")

    goal = effective_goal(tmp_path, base={"MINEKIN_ENV_FILE": str(path)})

    assert goal.milestone is not None
    assert goal.milestone.product_id == PICKAXE
    # The quantity was not named by the environment, so the saved document still
    # supplies it. The source list has to be per field, not one word for the goal.
    assert goal.milestone.quantity == 2
    assert goal.fields_from_environment == ("goal_product_id",)


def test_the_shell_outranks_the_env_file(tmp_path: Path) -> None:
    path = _env_file(tmp_path, f"{GOAL_PRODUCT_VARIABLE}={TABLE}\n")

    goal = effective_goal(
        tmp_path,
        base={
            "MINEKIN_ENV_FILE": str(path),
            GOAL_PRODUCT_VARIABLE: PICKAXE,
        },
    )

    assert goal.milestone is not None
    assert goal.milestone.product_id == PICKAXE
    assert goal.fields_from_environment == ("goal_product_id",)


def test_a_quantity_from_the_file_and_a_product_from_the_document_are_one_goal(
    tmp_path: Path,
) -> None:
    save_operator_config(tmp_path, OperatorConfig(goal_product_id=TABLE))
    path = _env_file(tmp_path, f"{GOAL_QUANTITY_VARIABLE}=3\n")

    goal = effective_goal(tmp_path, base={"MINEKIN_ENV_FILE": str(path)})

    assert goal.milestone is not None
    assert goal.milestone.product_id == TABLE
    assert goal.milestone.quantity == 3
    assert goal.fields_from_environment == ("goal_quantity",)


def test_an_environment_quantity_without_a_product_is_no_goal_not_an_error(
    tmp_path: Path,
) -> None:
    path = _env_file(tmp_path, f"{GOAL_QUANTITY_VARIABLE}=3\n")

    goal = effective_goal(tmp_path, base={"MINEKIN_ENV_FILE": str(path)})

    assert goal.milestone is None
    assert goal.goal_error is None
    assert goal.fields_from_environment == ("goal_quantity",)
    assert goal.unreadable is False


def test_a_malformed_environment_goal_is_refused_by_name(tmp_path: Path) -> None:
    save_operator_config(tmp_path, OperatorConfig(goal_product_id=TABLE))
    path = _env_file(tmp_path, f"{GOAL_PRODUCT_VARIABLE}=Not An Id\n")

    goal = effective_goal(tmp_path, base={"MINEKIN_ENV_FILE": str(path)})

    assert goal.milestone is None
    assert goal.goal_error is not None
    assert GOAL_PRODUCT_VARIABLE in goal.goal_error
    assert goal.fields_from_environment == ("goal_product_id",)
    assert goal.unreadable is True


def test_an_unreadable_env_file_is_named_before_the_saved_document(tmp_path: Path) -> None:
    save_operator_config(tmp_path, OperatorConfig(goal_product_id=TABLE))
    path = tmp_path / "launch.env"
    path.write_bytes(b"\xff\xfe")

    goal = effective_goal(tmp_path, base={"MINEKIN_ENV_FILE": str(path)})

    assert goal.milestone is None
    assert goal.environment_file_error is not None
    assert goal.saved_config_error is None
    assert goal.goal_error is None
    assert goal.unreadable is True


def test_an_unreadable_saved_document_is_named_even_when_the_file_names_a_goal(
    tmp_path: Path,
) -> None:
    config_path(tmp_path).write_text("{ not json", encoding="utf-8")
    path = _env_file(tmp_path, f"{GOAL_PRODUCT_VARIABLE}={PICKAXE}\n")

    goal = effective_goal(tmp_path, base={"MINEKIN_ENV_FILE": str(path)})

    assert goal.milestone is None
    assert goal.environment_file_error is None
    assert goal.saved_config_error is not None
    assert goal.goal_error is None
    assert goal.unreadable is True
