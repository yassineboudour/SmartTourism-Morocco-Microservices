"""Transparent travel-budget calculations without pretending unknown prices are facts."""
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from shared.config import reject_nul

Money = Decimal
PriceKind = Literal["verified", "user_provided", "indicative", "unknown"]


class Cost(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["accommodation", "intercity_transport", "local_transport", "food", "activities", "other"]
    amount: Money | None = Field(None, ge=0, decimal_places=2)
    pricing: PriceKind = "unknown"
    source: Annotated[str, AfterValidator(reject_nul)] | None = Field(None, max_length=240)
    reference_date: Annotated[str, AfterValidator(reject_nul)] | None = Field(None, max_length=40)
    included: bool = False
    already_paid: bool = False
    note: Annotated[str, AfterValidator(reject_nul)] | None = Field(None, max_length=240)

    @model_validator(mode="after")
    def honest_price(self):
        if self.pricing == "unknown" and self.amount is not None:
            raise ValueError("An unknown price cannot have an amount")
        if self.pricing != "unknown" and self.amount is None:
            raise ValueError("A known price requires an amount")
        if self.pricing == "verified" and not (self.source and self.reference_date):
            raise ValueError("A verified price requires source and reference_date")
        return self


class BudgetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    budget: Money = Field(gt=0, le=10_000_000, decimal_places=2)
    scope: Literal["total", "per_person"] = "total"
    currency: Literal["MAD"] = "MAD"
    travelers: int = Field(1, ge=1, le=50)
    days: int = Field(1, ge=1, le=60)
    comfort: Literal["economy", "standard", "comfortable"] = "standard"
    prefer_free: bool = False
    costs: list[Cost] = Field(default_factory=list, max_length=100)


class BudgetResult(BaseModel):
    currency: Literal["MAD"] = "MAD"
    available_total: Money
    known_total: Money
    payable_total: Money
    remaining_known: Money
    status: Literal["within_known_costs", "over_budget", "indeterminate"]
    unknown_categories: list[str]
    breakdown: list[Cost]
    warnings: list[str]


def calculate(data: BudgetInput) -> BudgetResult:
    available = data.budget * (data.travelers if data.scope == "per_person" else 1)
    known = sum((c.amount or Decimal(0)) for c in data.costs)
    payable = sum((c.amount or Decimal(0)) for c in data.costs if not c.included and not c.already_paid)
    unknown = sorted({c.category for c in data.costs if c.pricing == "unknown"})
    remaining = (available - payable).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    status = "over_budget" if remaining < 0 else ("indeterminate" if unknown else "within_known_costs")
    warnings = []
    if unknown:
        warnings.append("Le solde est provisoire : certains coûts sont inconnus.")
    if any(c.pricing == "indicative" for c in data.costs):
        warnings.append("Les montants indicatifs sont des hypothèses de planification, pas des prix actuels garantis.")
    return BudgetResult(
        available_total=available,
        known_total=known,
        payable_total=payable,
        remaining_known=remaining,
        status=status,
        unknown_categories=unknown,
        breakdown=data.costs,
        warnings=warnings,
    )


def scenario(data: BudgetInput, variation: Decimal) -> BudgetResult:
    varied = data.model_copy(deep=True)
    for cost in varied.costs:
        if cost.pricing == "indicative" and cost.amount is not None and not cost.included and not cost.already_paid:
            cost.amount = max(Decimal(0), (cost.amount * variation).quantize(Decimal("0.01")))
    return calculate(varied)
