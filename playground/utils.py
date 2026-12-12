from collections.abc import Mapping, Sequence
from typing import Any


def calculate_average(numbers: Sequence[float] | None) -> float:
    """Return the arithmetic mean of a sequence of numbers.

    Args:
        numbers: A sequence of numeric values.

    Returns:
        The average as a float, or 0.0 if ``numbers`` is empty or None.
    """
    if not numbers:
        return 0.0
    total = 0
    for num in numbers:
        total += num
    return total / len(numbers)


def get_user_name(user: Mapping[str, Any] | None) -> str:
    """Return the user's name in uppercase.

    Args:
        user: A dict that may contain a ``"name"`` key.

    Returns:
        The uppercased name, or an empty string if ``user`` is empty or None,
        or has no non-empty ``"name"``.
    """
    if not user or not user.get("name"):
        return ""
    return user["name"].upper()
