
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from app.config import MAX_JOB_SIZE


class LookupRequest(BaseModel):
    mc_number: str = Field(min_length=1, max_length=20)


class BatchRequest(BaseModel):
    start_mc: int = Field(ge=1)
    end_mc: int = Field(ge=1)
    request_delay_seconds: float = Field(
        default=1.0,
        ge=0.5,
        le=60.0
    )

    @model_validator(mode="after")
    def validate_range(self):
        if self.end_mc < self.start_mc:
            raise ValueError(
                "end_mc must be greater than or equal to start_mc"
            )

        count = self.end_mc - self.start_mc + 1

        if count > MAX_JOB_SIZE:
            raise ValueError(
                f"A batch can contain at most {MAX_JOB_SIZE:,} MC numbers"
            )

        return self


class JobAccepted(BaseModel):
    job_id: str
    start_mc: int
    end_mc: int
    total: int
    status: str
