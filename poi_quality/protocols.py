"""Protocols and lightweight rule wrapper for POI quality evaluation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from poi_normalization.models import NormalizedRecord
from poi_quality.models import QualityContext, QualityDimension, RuleResult


class QualityRule(Protocol):
    """Interface implemented by all independent quality rules."""

    rule_id: str
    dimension: QualityDimension

    def evaluate(
        self,
        record: NormalizedRecord,
        context: QualityContext,
    ) -> RuleResult:
        ...


RuleEvaluator = Callable[[NormalizedRecord, QualityContext], RuleResult]


@dataclass(frozen=True)
class FunctionRule:
    """Lightweight wrapper turning a plain evaluator function into a QualityRule."""

    rule_id: str
    dimension: QualityDimension
    evaluator: RuleEvaluator

    def evaluate(
        self,
        record: NormalizedRecord,
        context: QualityContext,
    ) -> RuleResult:
        return self.evaluator(record, context)
