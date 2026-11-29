from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import (
    DEFAULT_REQUEST_DELAY,
    MAX_JOB_SIZE,
    MAX_REQUEST_DELAY,
    MIN_REQUEST_DELAY,
)


class LookupRequest(BaseModel):
    mc_number: str = Field(min_length=1, max_length=20)

    @field_validator("mc_number")
    @classmethod
    def _validate_mc(cls, value: str) -> str:
        mc = value.strip().upper()
        if mc.startswith("MC"):
            mc = mc[2:].strip()
        if not mc.isdigit():
            raise ValueError("MC number must contain digits only")
        if not 1 <= len(mc) <= 10:
            raise ValueError("MC number must be between 1 and 10 digits")
        return mc


class BatchRequest(BaseModel):
    start_mc: int = Field(ge=1, le=99_999_999)
    end_mc: int = Field(ge=1, le=99_999_999)
    request_delay_seconds: float = Field(
        default=DEFAULT_REQUEST_DELAY, ge=MIN_REQUEST_DELAY, le=MAX_REQUEST_DELAY
    )

    @model_validator(mode="after")
    def validate_range(self):
        if self.end_mc < self.start_mc:
            raise ValueError("Ending MC must be greater than or equal to the starting MC")
        count = self.end_mc - self.start_mc + 1
        if count > MAX_JOB_SIZE:
            raise ValueError(
                f"A batch can contain at most {MAX_JOB_SIZE:,} MC numbers (requested {count:,})"
            )
        return self

    @property
    def total(self) -> int:
        return self.end_mc - self.start_mc + 1


class JobAccepted(BaseModel):
    job_id: str
    start_mc: int
    end_mc: int
    total: int
    status: str
