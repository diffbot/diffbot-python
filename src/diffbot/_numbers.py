"""Range checks for the numbers a caller passes in.

An out-of-range number is always rejected, never clamped or dropped. NaN and the
infinities are never in range. Messages don't repeat the value, which can be huge.
"""

import math
import numbers
import threading
from typing import Any, Mapping, Optional

from .errors import ValidationError

MAX_INTEGER = 2**63 - 1
#: The longest wait, in seconds, the platform's clock functions accept.
MAX_SECONDS = threading.TIMEOUT_MAX


def _allowed(minimum: float, maximum: Optional[float], special: Optional[float]) -> str:
    limits = (
        f"at least {minimum}" if maximum is None else f"from {minimum} to {maximum}"
    )
    return limits if special is None else f"{limits}, or {special}"


def check_integer(
    name: str,
    value: Any,
    *,
    minimum: int,
    maximum: int = MAX_INTEGER,
    special: Optional[int] = None,
) -> int:
    """Return ``value`` as an ``int`` if it is a whole number in range or equal to ``special``."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, numbers.Integral):
        whole = int(value)
        if minimum <= whole <= maximum or whole == special:
            return whole
    shown_maximum = None if maximum == MAX_INTEGER else maximum
    raise ValidationError(
        f"{name} must be a whole number {_allowed(minimum, shown_maximum, special)}"
    )


def check_number(
    name: str,
    value: Any,
    *,
    minimum: float,
    maximum: float,
    special: Optional[float] = None,
) -> float:
    """Return ``value`` if it is a finite number in range or equal to ``special``."""
    if isinstance(value, (int, float)) and (
        minimum <= value <= maximum or value == special
    ):
        return value
    raise ValidationError(
        f"{name} must be a number {_allowed(minimum, maximum, special)}"
    )


def check_seconds(name: str, value: Any, *, special: Optional[float] = None) -> float:
    """Return ``value`` if it is a wait of zero or more seconds, or equal to ``special``."""
    return check_number(name, value, minimum=0, maximum=MAX_SECONDS, special=special)


def check_timeout(value: Any) -> Any:
    """Check a transport timeout. ``None`` (no limit) and ``httpx.Timeout`` pass through."""
    if isinstance(value, (int, float)) and not 0 < value <= MAX_SECONDS:
        raise ValidationError(
            "timeout must be a positive, finite number of seconds, or None"
        )
    return value


def check_finite(name: str, value: Any) -> None:
    """Reject NaN and the infinities anywhere inside a caller-supplied value."""
    if isinstance(value, float) and not math.isfinite(value):
        raise ValidationError(f"{name} must not contain NaN or infinity")
    if isinstance(value, Mapping):
        value = list(value.values())
    if isinstance(value, (list, tuple)):
        for item in value:
            check_finite(name, item)
