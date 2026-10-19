"""Stable model-independent data contract consumed by ProgramGarden.

These seven fields describe a candidate, never broker admission. Existing
authentication, freshness, order_authorized and execution gates still apply.
Model/feature versions are deliberately absent from this consumer contract.
"""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProgramGardenSignal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signal: Literal["BUY", "SELL", "HOLD"]
    contract: str = Field(pattern=r"^MNQ[HMUZ][0-9]{2}$")
    quantity: Annotated[int, Field(strict=True, ge=0, le=1)]
    command_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    stop_points: float | None = Field(default=None, strict=True, gt=0, allow_inf_nan=False)
    target_points: float | None = Field(default=None, strict=True, gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def coherent(self):
        if self.signal == "HOLD":
            if self.quantity != 0 or any(v is not None for v in
                (self.command_id, self.stop_points, self.target_points)):
                raise ValueError("HOLD_MUST_NOT_CARRY_AN_ORDER")
        elif self.quantity != 1 or any(v is None for v in
                (self.command_id, self.stop_points, self.target_points)):
            raise ValueError("ONE_CONTRACT_CANDIDATE_AND_PROTECTION_REQUIRED")
        return self


def hold_signal(contract):
    return ProgramGardenSignal(signal="HOLD", contract=contract, quantity=0).model_dump()


def candidate_signal(candidate):
    return ProgramGardenSignal(signal=candidate.side, contract=candidate.contract,
        quantity=candidate.quantity, command_id=candidate.command_id,
        stop_points=candidate.stop_points, target_points=candidate.target_points).model_dump()
