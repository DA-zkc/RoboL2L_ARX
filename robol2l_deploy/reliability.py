"""Service I/O budgets and typed failures, not motion/arrival safety limits."""
from dataclasses import dataclass
import math
from robol2l_deploy.common.errors import ApiError, ErrorCode


@dataclass(frozen=True)
class IOBudgets:
    observation_s: float = 15.
    camera_start_s: float = 15.
    camera_frame_s: float = 5.
    camera_close_s: float = 2.
    camera_retry_s: float = 2.
    camera_stale_s: float = 5.
    owner_rpc_s: float = 10.
    health_rpc_s: float = 2.
    health_stale_s: float = 5.

    @classmethod
    def from_config(cls, value=None):
        value = value or {}
        if set(value) - set(cls.__dataclass_fields__):
            raise ValueError('unknown_service_io_budget')
        if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in value.values()):
            raise ValueError('positive_service_io_budget_required')
        return cls(**value)


def camera_error(serial, reason, *, timeout=False, **details):
    return ApiError(ErrorCode.TIMEOUT if timeout else ErrorCode.PROVIDER_UNAVAILABLE,
                    reason, details=dict(component='camera', serial=serial, **details))


def cancelled(component='observation'):
    return ApiError(ErrorCode.CANCELLED, 'operation_cancelled', details=dict(component=component))
