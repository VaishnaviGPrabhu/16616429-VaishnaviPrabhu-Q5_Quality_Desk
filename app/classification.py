"""Exact Decimal-based measurement classification against part specifications."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Literal

Classification = Literal["PASS", "REWORK", "SCRAP", "REVIEW_REQUIRED"]
ReviewReason = Literal["SUSPICIOUS", "UNSPECIFIED_REGION"]

_DECIMAL_PATTERN = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_PLAUSIBLE_MIN_MULTIPLIER = Decimal("0.5")
_PLAUSIBLE_MAX_MULTIPLIER = Decimal("2")
TERMINAL_SCRAP_REASON = "MAX_REWORK_CYCLES_EXCEEDED"


@dataclass(frozen=True)
class PartSpec:
    """Exact decimal specification bounds loaded from part_specs."""

    part_number: str
    nominal_mm: Decimal | None
    nominal_tolerance_mm: Decimal | None
    pass_min_mm: Decimal
    pass_max_mm: Decimal
    rework_min_mm: Decimal | None
    rework_max_mm: Decimal | None
    scrap_below_mm: Decimal | None
    scrap_above_mm: Decimal | None
    review_policy: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> PartSpec:
        """Build a PartSpec from a SQLite row using exact Decimal values."""
        return cls(
            part_number=row["part_number"],
            nominal_mm=_opt_decimal(row["nominal_mm"]),
            nominal_tolerance_mm=_opt_decimal(row["nominal_tolerance_mm"]),
            pass_min_mm=Decimal(row["pass_min_mm"]),
            pass_max_mm=Decimal(row["pass_max_mm"]),
            rework_min_mm=_opt_decimal(row["rework_min_mm"]),
            rework_max_mm=_opt_decimal(row["rework_max_mm"]),
            scrap_below_mm=_opt_decimal(row["scrap_below_mm"]),
            scrap_above_mm=_opt_decimal(row["scrap_above_mm"]),
            review_policy=row["review_policy"],
        )


@dataclass(frozen=True)
class ClassificationOutcome:
    """Result of classifying a measurement against a part specification."""

    classification: Classification
    review_reason: ReviewReason | None = None
    is_terminal_scrap: bool = False
    terminal_scrap_reason: str | None = None
    is_suspicious: bool = False
    parsed_value: Decimal | None = None


def _opt_decimal(raw: str | None) -> Decimal | None:
    return None if raw is None else Decimal(raw)


def _parse_exact_decimal(raw_value: str) -> Decimal | None:
    text = raw_value.strip()
    if not text or not _DECIMAL_PATTERN.fullmatch(text):
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    return value


def classify_measurement(
    raw_value: str,
    spec: PartSpec,
    *,
    rework_cycle: int = 0,
    operator_flagged_suspicious: bool = False,
) -> ClassificationOutcome:
    """Classify a decimal measurement string without floating-point arithmetic.

    Precedence:
    1. Empty string raises ValueError (caller returns 422).
    2. Operator-flagged, malformed/non-finite, or nominal-implausible
       (outside [0.5 * nominal, 2 * nominal]) -> REVIEW_REQUIRED (SUSPICIOUS).
    3. Inclusive PASS, REWORK (terminal SCRAP if rework_cycle >= 2), or SCRAP.
    4. Any remaining unmatched value -> REVIEW_REQUIRED (UNSPECIFIED_REGION).
    """
    text = raw_value.strip()
    if not text:
        raise ValueError("measured_value must not be empty")

    value = _parse_exact_decimal(text)
    if operator_flagged_suspicious or value is None:
        return ClassificationOutcome(
            classification="REVIEW_REQUIRED",
            review_reason="SUSPICIOUS",
            is_suspicious=True,
            parsed_value=value,
        )

    if spec.nominal_mm is not None:
        min_plausible = spec.nominal_mm * _PLAUSIBLE_MIN_MULTIPLIER
        max_plausible = spec.nominal_mm * _PLAUSIBLE_MAX_MULTIPLIER
        if value < min_plausible or value > max_plausible:
            return ClassificationOutcome(
                classification="REVIEW_REQUIRED",
                review_reason="SUSPICIOUS",
                is_suspicious=True,
                parsed_value=value,
            )

    if spec.pass_min_mm <= value <= spec.pass_max_mm:
        return ClassificationOutcome(classification="PASS", parsed_value=value)

    if (
        spec.rework_min_mm is not None
        and spec.rework_max_mm is not None
        and spec.rework_min_mm <= value <= spec.rework_max_mm
    ):
        if rework_cycle >= 2:
            return ClassificationOutcome(
                classification="SCRAP",
                is_terminal_scrap=True,
                terminal_scrap_reason=TERMINAL_SCRAP_REASON,
                parsed_value=value,
            )
        return ClassificationOutcome(classification="REWORK", parsed_value=value)

    if (spec.scrap_below_mm is not None and value < spec.scrap_below_mm) or (
        spec.scrap_above_mm is not None and value > spec.scrap_above_mm
    ):
        return ClassificationOutcome(classification="SCRAP", parsed_value=value)

    return ClassificationOutcome(
        classification="REVIEW_REQUIRED",
        review_reason="UNSPECIFIED_REGION",
        is_suspicious=False,
        parsed_value=value,
    )
