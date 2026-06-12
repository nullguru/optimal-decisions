"""
Confidence bands.

A small value object representing a low/expected/high estimate. The TCO model
is analytical (target +-20% accuracy), so every headline figure is surfaced as
a band rather than a false-precision point estimate.

Band arithmetic keeps the three tracks aligned so bands can be summed and
scaled through the TCO computation. Note: subtraction/division flip low<->high
because, e.g., a HIGH resale value yields a LOW total cost.
"""

from dataclasses import dataclass


@dataclass
class Band:
    low: float
    expected: float
    high: float

    def __add__(self, other: "Band") -> "Band":
        if isinstance(other, Band):
            return Band(self.low + other.low, self.expected + other.expected, self.high + other.high)
        return Band(self.low + other, self.expected + other, self.high + other)

    __radd__ = __add__

    def __sub__(self, other) -> "Band":
        """Subtract: a higher subtrahend lowers the result, so tracks invert."""
        if isinstance(other, Band):
            return Band(self.low - other.high, self.expected - other.expected, self.high - other.low)
        return Band(self.low - other, self.expected - other, self.high - other)

    def __mul__(self, k: float) -> "Band":
        return Band(self.low * k, self.expected * k, self.high * k)

    __rmul__ = __mul__

    def scale(self, low_k: float, high_k: float) -> "Band":
        """Apply independent multipliers to the low and high tracks."""
        return Band(self.expected * low_k, self.expected, self.expected * high_k)

    def to_dict(self) -> dict:
        return {
            "low": round(self.low),
            "expected": round(self.expected),
            "high": round(self.high),
        }


def band(expected: float, spread: float = 0.20) -> Band:
    """Build a symmetric +-spread band around an expected value."""
    return Band(expected * (1 - spread), expected, expected * (1 + spread))
