"""The operator-config seam: persistence, the secret boundary, version policy, env overlay."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minekin_core.domain.decision_policy import (
    DECISION_POLICY_VARIABLE,
    DecisionPolicy,
    decision_policy_from_environment,
)
from minekin_core.domain.errors import MinekinError
from minekin_core.domain.operator_config import (
    CONFIG_FILE_NAME,
    SCHEMA_VERSION,
    ConfigRefusal,
    OperatorConfig,
    apply_operator_config,
    config_path,
    launch_environment,
    load_operator_config,
    save_operator_config,
)


def _full_config() -> OperatorConfig:
    return OperatorConfig(
        model_provider="openai_compatible",
        model_base_url="https://example.test/v1",
        model_name="some/model",
        model_api_key_env="MINEKIN_COMMANDCODE_API_KEY",
        model_timeout_ms=8000,
        model_run_cost_cap=200000,
        goal_product_id="minecraft:stick",
        goal_quantity=4,
        goal_source_item_id="minecraft:oak_log",
        goal_direction="hold_a_stick",
    )


def test_empty_config_writes_no_fields_and_fills_nothing(tmp_path: Path) -> None:
    config = OperatorConfig()
    assert config.is_empty()
    assert config.to_environment() == {}
    saved = save_operator_config(tmp_path, config)
    document = json.loads(config_path(tmp_path).read_text(encoding="utf-8"))
    assert document["fields"] == {}
    assert saved.is_empty()
    environ: dict[str, str] = {}
    assert apply_operator_config(config, environ) == ()
    assert environ == {}


def test_save_load_round_trips_every_field(tmp_path: Path) -> None:
    original = _full_config()
    save_operator_config(tmp_path, original)
    loaded = load_operator_config(tmp_path)
    assert loaded == original


def test_document_is_versioned_and_holds_no_key_value(tmp_path: Path) -> None:
    save_operator_config(tmp_path, _full_config())
    text = config_path(tmp_path).read_text(encoding="utf-8")
    document = json.loads(text)
    assert document["schemaVersion"] == SCHEMA_VERSION
    # The key's *name* is stored; its value never is, and no field is called a key.
    assert document["fields"]["model_api_key_env"] == "MINEKIN_COMMANDCODE_API_KEY"
    assert "sk-" not in text


def test_write_leaves_no_temporary_file_behind(tmp_path: Path) -> None:
    save_operator_config(tmp_path, _full_config())
    leftovers = [p.name for p in tmp_path.iterdir() if p.name != CONFIG_FILE_NAME]
    assert leftovers == []


def test_a_credential_shaped_value_is_refused(tmp_path: Path) -> None:
    # 40+ chars of token in a field that holds only names/urls/ids: refused before it reaches disk.
    leaked = "x" * 48
    config = OperatorConfig(model_name=leaked)
    with pytest.raises(ConfigRefusal) as raised:
        save_operator_config(tmp_path, config)
    assert raised.value.field == "model_name"
    assert not config_path(tmp_path).exists()


def test_api_key_env_must_be_a_bare_name_not_a_key(tmp_path: Path) -> None:
    with pytest.raises(ConfigRefusal):
        save_operator_config(tmp_path, OperatorConfig(model_api_key_env="super:secret:blob"))
    # A real variable name is accepted.
    save_operator_config(tmp_path, OperatorConfig(model_api_key_env="MINEKIN_COMMANDCODE_API_KEY"))


def test_unknown_provider_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigRefusal):
        save_operator_config(tmp_path, OperatorConfig(model_provider="magic"))


def test_bad_item_id_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigRefusal):
        save_operator_config(tmp_path, OperatorConfig(goal_product_id="NotAnItemId"))


def test_goal_quantity_is_bounded_to_one_ask(tmp_path: Path) -> None:
    with pytest.raises(ConfigRefusal):
        save_operator_config(
            tmp_path, OperatorConfig(goal_product_id="minecraft:stick", goal_quantity=999999)
        )
    with pytest.raises(ConfigRefusal):
        # bool is an int subclass; a JSON true must not read as a count.
        save_operator_config(tmp_path, OperatorConfig(goal_quantity=True))  # type: ignore[arg-type]


def test_absent_file_is_an_empty_config(tmp_path: Path) -> None:
    assert load_operator_config(tmp_path) == OperatorConfig()


def test_malformed_json_is_a_named_error(tmp_path: Path) -> None:
    config_path(tmp_path).write_text("{ not json", encoding="utf-8")
    with pytest.raises(MinekinError):
        load_operator_config(tmp_path)


def test_a_different_major_is_refused_by_name(tmp_path: Path) -> None:
    config_path(tmp_path).write_text(
        json.dumps({"schemaVersion": "minekin-operator-config/2.0", "fields": {}}), encoding="utf-8"
    )
    with pytest.raises(MinekinError):
        load_operator_config(tmp_path)


def test_a_later_minor_and_unknown_fields_are_read_forward(tmp_path: Path) -> None:
    config_path(tmp_path).write_text(
        json.dumps(
            {
                "schemaVersion": "minekin-operator-config/1.4",
                "fields": {"model_provider": "off", "a_field_from_the_future": 7},
            }
        ),
        encoding="utf-8",
    )
    loaded = load_operator_config(tmp_path)
    assert loaded.model_provider == "off"
    assert loaded.model_name == ""


def test_apply_fills_only_names_absent_from_the_environment() -> None:
    config = _full_config()
    environ = {"MINEKIN_MODEL_PROVIDER": "off"}  # operator exported it; the file must lose
    applied = apply_operator_config(config, environ)
    assert environ["MINEKIN_MODEL_PROVIDER"] == "off"
    assert environ["MINEKIN_GOAL_PRODUCT"] == "minecraft:stick"
    assert environ["MINEKIN_MODEL_TIMEOUT_MS"] == "8000"
    # The already-set name is not reported as applied, and only names come back — never values.
    assert "MINEKIN_MODEL_PROVIDER" not in applied
    assert "MINEKIN_MODEL_BASE_URL" in applied
    assert all(environ[name] for name in applied)


def test_to_environment_uses_the_readers_own_variable_names() -> None:
    env = _full_config().to_environment()
    assert env["MINEKIN_MODEL_BASE_URL"] == "https://example.test/v1"
    assert env["MINEKIN_GOAL_SOURCE_ITEM"] == "minecraft:oak_log"


# ------------------------------------------------- the environment one managed launch would use


def test_a_launch_environment_fills_from_shell_then_file_then_saved_document(
    tmp_path: Path,
) -> None:
    """One shape for the launch and for every read that describes it.

    The shell's own name wins over the file, the file wins over the saved document,
    and a name in none of them is simply absent. Each name keeps the source it came
    from, so a page can say where the goal it shows was set.
    """

    save_operator_config(
        tmp_path,
        OperatorConfig(
            model_name="saved-model",
            goal_product_id="minecraft:stick",
            goal_source_item_id="minecraft:oak_log",
        ),
    )
    env_file = tmp_path / "launch.env"
    env_file.write_text("MINEKIN_MODEL=file-model\nMINEKIN_GOAL_QUANTITY=4\n", encoding="utf-8")
    base = {
        "MINEKIN_ENV_FILE": str(env_file),
        "MINEKIN_GOAL_PRODUCT": "minecraft:wooden_pickaxe",
    }

    launch = launch_environment(tmp_path, base=base)

    assert launch.error is None
    assert launch.environment["MINEKIN_GOAL_PRODUCT"] == "minecraft:wooden_pickaxe"
    assert launch.environment["MINEKIN_GOAL_QUANTITY"] == "4"
    assert launch.environment["MINEKIN_MODEL"] == "file-model"
    assert launch.environment["MINEKIN_GOAL_SOURCE_ITEM"] == "minecraft:oak_log"
    assert launch.origin("MINEKIN_GOAL_PRODUCT") == "shell"
    assert launch.origin("MINEKIN_GOAL_QUANTITY") == "file"
    assert launch.origin("MINEKIN_MODEL") == "file"
    assert launch.origin("MINEKIN_GOAL_SOURCE_ITEM") == "config"
    assert launch.origin("MINEKIN_GOAL_DIRECTION") == "default"
    assert launch.from_file == ("MINEKIN_MODEL", "MINEKIN_GOAL_QUANTITY")
    assert launch.from_config == ("MINEKIN_GOAL_SOURCE_ITEM",)
    # The launch reads a copy; the caller's mapping is not the process environment
    # and must not be changed by building it.
    assert base == {
        "MINEKIN_ENV_FILE": str(env_file),
        "MINEKIN_GOAL_PRODUCT": "minecraft:wooden_pickaxe",
    }


def test_an_unreadable_environment_file_is_reported_against_that_file(tmp_path: Path) -> None:
    env_file = tmp_path / "launch.env"
    env_file.write_bytes(b"\xff\xfe")

    launch = launch_environment(tmp_path, base={"MINEKIN_ENV_FILE": str(env_file)})

    assert launch.error_source == "environment_file"
    assert isinstance(launch.error, UnicodeError)
    assert launch.from_file == ()
    assert launch.from_config == ()
    assert launch.environment == {"MINEKIN_ENV_FILE": str(env_file)}


def test_an_unreadable_saved_document_is_reported_after_the_file_was_read(
    tmp_path: Path,
) -> None:
    config_path(tmp_path).write_text("{ not json", encoding="utf-8")
    env_file = tmp_path / "launch.env"
    env_file.write_text("MINEKIN_GOAL_PRODUCT=minecraft:stick\n", encoding="utf-8")

    launch = launch_environment(tmp_path, base={"MINEKIN_ENV_FILE": str(env_file)})

    assert launch.error_source == "saved_config"
    assert isinstance(launch.error, MinekinError)
    assert launch.environment["MINEKIN_GOAL_PRODUCT"] == "minecraft:stick"
    assert launch.from_file == ("MINEKIN_GOAL_PRODUCT",)
    assert launch.from_config == ()


# --------------------------------------------------------------------- the decision policy field


def test_an_old_document_without_a_policy_reads_as_the_model_default(tmp_path: Path) -> None:
    """A document written before this field existed is not an error and not a rule choice:
    the field reads empty, its environment selects nothing, and an unselected environment is
    the model policy -- the reader's default, never `rules`."""

    (tmp_path / CONFIG_FILE_NAME).write_text(
        json.dumps(
            {
                "schemaVersion": "minekin-operator-config/1.0",
                "fields": {"model_name": "some/model"},
            }
        ),
        encoding="utf-8",
    )

    loaded = load_operator_config(tmp_path)

    assert loaded.model_name == "some/model"
    assert loaded.decision_policy == ""
    assert DECISION_POLICY_VARIABLE not in loaded.to_environment()
    assert decision_policy_from_environment(loaded.to_environment()) is DecisionPolicy.MODEL


def test_an_explicit_rule_choice_round_trips_and_reaches_the_launch_environment(
    tmp_path: Path,
) -> None:
    saved = save_operator_config(tmp_path, OperatorConfig(decision_policy="rules"))

    assert saved.decision_policy == "rules"
    assert load_operator_config(tmp_path).decision_policy == "rules"
    assert saved.to_environment()[DECISION_POLICY_VARIABLE] == "rules"


def test_an_unknown_policy_is_refused_by_field_and_leaves_the_old_document_whole(
    tmp_path: Path,
) -> None:
    save_operator_config(tmp_path, OperatorConfig(decision_policy="rules"))

    with pytest.raises(ConfigRefusal) as raised:
        save_operator_config(tmp_path, OperatorConfig(decision_policy="sometimes"))

    assert raised.value.field == "decision_policy"
    assert "unknown policy" in raised.value.reason
    # The refused save wrote nothing: the previously saved rule choice is still the document.
    assert load_operator_config(tmp_path).decision_policy == "rules"


def test_a_credential_shaped_policy_value_is_refused_like_every_string_field(
    tmp_path: Path,
) -> None:
    """The new field is a name from a closed vocabulary, never a place a key can land: a
    pasted token is caught by the same secret-shape check the other string fields use."""

    with pytest.raises(ConfigRefusal) as raised:
        save_operator_config(tmp_path, OperatorConfig(decision_policy="sk-" + "a" * 40))

    assert raised.value.field == "decision_policy"
    assert "credential" in raised.value.reason
    assert not config_path(tmp_path).exists()
