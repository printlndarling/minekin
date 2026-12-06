"""The step row carries the reason the decision gave, beside the outcome's own reason.

`reason` is the verdict's failure token, empty for a confirmed step; `decision_reason` is
why the mind asked for that step in the first place. Without it a confirmed step reads as
"nothing to report" on the mind page, and the run document's sentence stays unreadable
until the run is sealed. These tests pin the payload shape the session writer hands the
recorder, including the empty case: a local decision has no model reason, and the row says
so with an empty member rather than dropping the key.
"""

from __future__ import annotations

from minekin_core.application.autonomous_play import AutonomousStep
from minekin_core.application.player_mind import (
    DECISION_FROM_LOCAL,
    DECISION_FROM_MODEL,
    MindDecisionKind,
    MindIntent,
)
from minekin_core.application.skill_plan import SkillPlan
from minekin_core.application.world_skills import SkillCall
from minekin_core.cli.session import autonomous_step_payload
from minekin_core.domain.world_actions import ActionResultClass, SkillOutcome

MODEL_REASON = "原木已经够了，先在工作台合成木镐。"  # noqa: RUF001 -- Chinese prose, not a typo
GOAL = "先挖木头，再合成木镐"  # noqa: RUF001 -- Chinese prose, not a typo


def step(
    *, source: str, reason: str, outcome_reason: str = "", survival_phase: str = ""
) -> AutonomousStep:
    intent = MindIntent(
        kind=MindDecisionKind.INTENT,
        plan=SkillPlan((SkillCall(name="craft", product_id="minecraft:wooden_pickaxe"),)),
        reason=reason,
        source=source,
        survival_phase=survival_phase,
    )
    return AutonomousStep(
        intent=intent,
        outcome=SkillOutcome(
            result=ActionResultClass.CONFIRMED,
            reason=outcome_reason,
            action_id="act-1",
        ),
        attribution=None,
        result_ref="obs-2",
    )


def test_a_model_step_records_the_reason_the_model_gave() -> None:
    payload = autonomous_step_payload(
        step(source=DECISION_FROM_MODEL, reason=MODEL_REASON),
        goal=GOAL,
        goal_product_id="minecraft:wooden_pickaxe",
        model_usage={},
    )

    assert payload["decision_reason"] == MODEL_REASON
    # The outcome's reason and the decision's reason are different facts: the confirmed
    # step has no failure token, and that emptiness is not a missing decision reason.
    assert payload["reason"] == ""
    assert payload["decision_source"] == DECISION_FROM_MODEL
    assert payload["goal"] == GOAL
    assert payload["product_id"] == "minecraft:wooden_pickaxe"


def test_a_local_step_records_an_empty_decision_reason_instead_of_dropping_the_member() -> None:
    payload = autonomous_step_payload(
        step(source=DECISION_FROM_LOCAL, reason=""),
        goal=GOAL,
        goal_product_id="minecraft:wooden_pickaxe",
        model_usage={},
    )

    assert payload["decision_reason"] == ""
    assert payload["decision_source"] == DECISION_FROM_LOCAL


def test_a_step_records_the_body_condition_its_decision_read() -> None:
    """The survival phase is the condition the intent was built on, not the outcome.

    A later reading decides the result; the phase belongs to the reading the mind chose
    from. Writing it empty when the intent carried none keeps the member present for
    every row of this shape, so a reader can tell a missing member from a decision
    that saw no body reading.
    """

    payload = autonomous_step_payload(
        step(source=DECISION_FROM_MODEL, reason=MODEL_REASON, survival_phase="hungry"),
        goal=GOAL,
        goal_product_id="minecraft:wooden_pickaxe",
        model_usage={},
    )

    assert payload["survival_phase"] == "hungry"
    empty = autonomous_step_payload(
        step(source=DECISION_FROM_MODEL, reason=MODEL_REASON),
        goal=GOAL,
        goal_product_id="minecraft:wooden_pickaxe",
        model_usage={},
    )
    assert empty["survival_phase"] == ""
