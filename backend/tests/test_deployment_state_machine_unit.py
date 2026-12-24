"""Unit tests for the central deployment state machine."""

from __future__ import annotations

import pytest

from app.domain.deployments import (
    ACTIVE_IN_FLIGHT_STATES,
    TERMINAL_STATES,
    DeploymentState,
    InvalidDeploymentTransitionError,
    can_transition,
    parse_deployment_state,
    validate_transition,
)


def test_happy_path_transitions_are_allowed() -> None:
    sequence = [
        DeploymentState.QUEUED,
        DeploymentState.VALIDATING,
        DeploymentState.BUILDING,
        DeploymentState.DEPLOYING,
        DeploymentState.STARTING,
        DeploymentState.HEALTH_CHECKING,
        DeploymentState.RUNNING,
        DeploymentState.STOPPING,
        DeploymentState.STOPPED,
    ]
    for current, target in zip(sequence, sequence[1:]):
        assert can_transition(current, target) is True
        validate_transition(current, target)


def test_direct_deploy_skipping_build_is_allowed() -> None:
    assert can_transition(DeploymentState.VALIDATING, DeploymentState.DEPLOYING) is True
    assert can_transition(DeploymentState.STARTING, DeploymentState.RUNNING) is True


@pytest.mark.parametrize(
    "current,target",
    [
        (DeploymentState.QUEUED, DeploymentState.RUNNING),
        (DeploymentState.RUNNING, DeploymentState.BUILDING),
        (DeploymentState.FAILED, DeploymentState.RUNNING),
        (DeploymentState.CANCELLED, DeploymentState.DEPLOYING),
        (DeploymentState.DELETED, DeploymentState.QUEUED),
        (DeploymentState.HEALTH_CHECKING, DeploymentState.BUILDING),
    ],
)
def test_invalid_transitions_are_rejected(
    current: DeploymentState, target: DeploymentState
) -> None:
    assert can_transition(current, target) is False
    with pytest.raises(InvalidDeploymentTransitionError):
        validate_transition(current, target)


def test_terminal_and_in_flight_sets_are_disjoint() -> None:
    assert TERMINAL_STATES.isdisjoint(ACTIVE_IN_FLIGHT_STATES)
    assert DeploymentState.RUNNING not in TERMINAL_STATES
    assert DeploymentState.RUNNING not in ACTIVE_IN_FLIGHT_STATES


def test_parse_deployment_state_parses_valid_and_rejects_unknown() -> None:
    assert parse_deployment_state("QUEUED") is DeploymentState.QUEUED
    with pytest.raises(ValueError):
        parse_deployment_state("NOT_A_REAL_STATE")
