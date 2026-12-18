import json

import pyarrow as pa
import pyarrow.flight as flight

from app.service.domain.errors import (
    ServiceError,
    conflict,
    failed_precondition,
    invalid,
    not_found,
    resource_exhausted,
)
from app.service.domain.job import ErrorCode

__all__ = [
    "ServiceError",
    "conflict",
    "failed_precondition",
    "invalid",
    "not_found",
    "resource_exhausted",
    "to_flight_exception",
]


def to_flight_exception(error: ServiceError) -> Exception:
    """Сопоставить сбои сервиса с ближайшим статусом, доступным в PyArrow Flight.

    PyArrow имеет выделенные Flight-исключения для аутентификации, авторизации,
    отмены, недоступности и внутренних сбоев. Остальные публичные соответствия
    дают статус-исключения Arrow (Invalid, KeyError и Capacity). В каждом
    сообщении сохраняется стабильный код приложения.
    """
    text = error.safe_text()
    if error.detail is not None:
        detail = json.dumps(
            error.detail,
            ensure_ascii=True,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")
        return flight.FlightServerError(text, detail)
    if error.code == ErrorCode.UNAUTHENTICATED:
        return flight.FlightUnauthenticatedError(text)
    if error.code == ErrorCode.PERMISSION_DENIED:
        return flight.FlightUnauthorizedError(text)
    if error.code == ErrorCode.NOT_FOUND:
        return pa.ArrowKeyError(text)
    if error.code in (ErrorCode.RESOURCE_EXHAUSTED, ErrorCode.DISK_FULL):
        return pa.ArrowCapacityError(text)
    if error.code == ErrorCode.CANCELLED:
        return flight.FlightCancelledError(text)
    if error.code in (ErrorCode.UNAVAILABLE, ErrorCode.DEVICE_UNAVAILABLE):
        return flight.FlightUnavailableError(text)
    if error.code in (
        ErrorCode.INTERNAL,
        ErrorCode.DEVICE_LOST,
        ErrorCode.EXECUTION_INTERRUPTED,
        ErrorCode.SUBPROCESS_FAILED,
        ErrorCode.SUBPROCESS_HUNG,
        ErrorCode.MALFORMED_OUTPUT,
        ErrorCode.GPU_OUT_OF_MEMORY,
        ErrorCode.RECOVERY_CHECKPOINT_UNAVAILABLE,
        ErrorCode.RECOVERY_CHECKPOINT_INCOMPATIBLE,
        ErrorCode.RECOVERY_INPUT_UNAVAILABLE,
    ):
        return flight.FlightInternalError(text)
    return pa.ArrowInvalid(text)
