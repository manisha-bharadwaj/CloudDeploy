"""Central deployment lifecycle enum and state-transition validation.

Pure domain module: no FastAPI, SQLAlchemy, Docker SDK, Celery, or Redis imports.
"""

from __future__ import annotations

from enum import StrEnum


class DeploymentState(StrEnum):
    """Provider-neutral deployment lifecycle states (see architecture §11)."""

    QUEUED = "QUEUED"
    VALIDATING = "VALIDATING"
    BUILDING = "BUILDING"
    PUSHING_IMAGE = "PUSHING_IMAGE"
    DEPLOYING = "DEPLOYING"
    STARTING = "STARTING"
    HEALTH_CHECKING = "HEALTH_CHECKING"
    RUNNING = "RUNNING"
    FAILED = "FAILED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    ROLLING_BACK = "ROLLING_BACK"
    DELETING = "DELETING"
    DELETED = "DELETED"


TERMINAL_STATES: frozenset[DeploymentState] = frozenset(
    {
        DeploymentState.FAILED,
        DeploymentState.CANCELLED,
        DeploymentState.STOPPED,
        DeploymentState.DELETED,
    }
)

ACTIVE_IN_FLIGHT_STATES: frozenset[DeploymentState] = frozenset(
    {
        DeploymentState.QUEUED,
        DeploymentState.VALIDATING,
        DeploymentState.BUILDING,
        DeploymentState.PUSHING_IMAGE,
        DeploymentState.DEPLOYING,
        DeploymentState.STARTING,
        DeploymentState.HEALTH_CHECKING,
        DeploymentState.CANCEL_REQUESTED,
        DeploymentState.STOPPING,
        DeploymentState.ROLLING_BACK,
        DeploymentState.DELETING,
    }
)

ALLOWED_TRANSITIONS: dict[DeploymentState, frozenset[DeploymentState]] = {
    DeploymentState.QUEUED: frozenset(
        {
            DeploymentState.VALIDATING,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
            DeploymentState.FAILED,
        }
    ),
    DeploymentState.VALIDATING: frozenset(
        {
            DeploymentState.BUILDING,
            DeploymentState.DEPLOYING,
            DeploymentState.FAILED,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
        }
    ),
    DeploymentState.BUILDING: frozenset(
        {
            DeploymentState.PUSHING_IMAGE,
            DeploymentState.DEPLOYING,
            DeploymentState.FAILED,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
        }
    ),
    DeploymentState.PUSHING_IMAGE: frozenset(
        {
            DeploymentState.DEPLOYING,
            DeploymentState.FAILED,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
        }
    ),
    DeploymentState.DEPLOYING: frozenset(
        {
            DeploymentState.STARTING,
            DeploymentState.FAILED,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
        }
    ),
    DeploymentState.STARTING: frozenset(
        {
            DeploymentState.HEALTH_CHECKING,
            DeploymentState.RUNNING,
            DeploymentState.FAILED,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
        }
    ),
    DeploymentState.HEALTH_CHECKING: frozenset(
        {
            DeploymentState.RUNNING,
            DeploymentState.FAILED,
            DeploymentState.CANCEL_REQUESTED,
            DeploymentState.CANCELLED,
        }
    ),
    DeploymentState.RUNNING: frozenset(
        {
            DeploymentState.STOPPING,
            DeploymentState.ROLLING_BACK,
            DeploymentState.DELETING,
            DeploymentState.FAILED,
        }
    ),
    DeploymentState.CANCEL_REQUESTED: frozenset(
        {
            DeploymentState.CANCELLED,
            DeploymentState.FAILED,
        }
    ),
    DeploymentState.STOPPING: frozenset(
        {
            DeploymentState.STOPPED,
            DeploymentState.FAILED,
        }
    ),
    DeploymentState.ROLLING_BACK: frozenset(
        {
            DeploymentState.RUNNING,
            DeploymentState.FAILED,
        }
    ),
    DeploymentState.DELETING: frozenset(
        {
            DeploymentState.DELETED,
            DeploymentState.FAILED,
        }
    ),
    DeploymentState.FAILED: frozenset({DeploymentState.DELETING}),
    DeploymentState.CANCELLED: frozenset({DeploymentState.DELETING}),
    DeploymentState.STOPPED: frozenset(
        {DeploymentState.STARTING, DeploymentState.DELETING}
    ),
    DeploymentState.DELETED: frozenset(),
}


class InvalidDeploymentTransitionError(ValueError):
    """Raised when a deployment attempts a disallowed state transition."""

    def __init__(self, current: DeploymentState, target: DeploymentState) -> None:
        super().__init__(
            f"Invalid deployment state transition from {current.value} to {target.value}."
        )
        self.current = current
        self.target = target


def parse_deployment_state(value: str) -> DeploymentState:
    """Parse a persisted state string into ``DeploymentState``."""
    return DeploymentState(value)


def can_transition(current: DeploymentState, target: DeploymentState) -> bool:
    """Return True when ``current -> target`` is permitted."""
    return target in ALLOWED_TRANSITIONS.get(current, frozenset())


def validate_transition(current: DeploymentState, target: DeploymentState) -> None:
    """Raise ``InvalidDeploymentTransitionError`` when transition is invalid."""
    if not can_transition(current, target):
        raise InvalidDeploymentTransitionError(current, target)
