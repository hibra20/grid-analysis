"""Versioned, source-neutral import contract. All simulation timestamps are UTC."""

from datetime import datetime, timezone
from typing import Literal
from typing import Annotated
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    field_validator,
    model_validator,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Element(StrictModel):
    id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=300)
    className: str | None = Field(default=None, max_length=100)
    type: str = Field(min_length=1, max_length=100)
    path: str | None = Field(default=None, max_length=2000)


class Run(StrictModel):
    id: str = Field(min_length=1, max_length=200)
    name: str = Field(min_length=1, max_length=300)
    project: str = Field(min_length=1, max_length=300)
    study_case: str = Field(min_length=1, max_length=300)
    source: str = Field(min_length=1, max_length=100)
    status: Literal["completed", "partial", "failed"] = "completed"


class Metric(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,63}$")
    name: str = Field(min_length=1, max_length=200)
    unit: str = Field(max_length=40)
    lower: FiniteFloat | None = None
    upper: FiniteFloat | None = None

    @model_validator(mode="after")
    def bounds(self):
        if (
            self.lower is not None
            and self.upper is not None
            and self.lower >= self.upper
        ):
            raise ValueError("lower must be less than upper")
        return self


class Sample(StrictModel):
    timestamp: datetime
    element_id: str
    metric_id: str
    value: Annotated[FiniteFloat, Field(strict=True)] | None
    status: Literal["ok", "warning", "failed"] = "ok"

    @field_validator("timestamp", mode="before")
    @classmethod
    def timestamp_type(cls, value):
        if not isinstance(value, (str, datetime)):
            raise ValueError("Use an ISO-8601 timestamp with a timezone offset")
        return value

    @field_validator("timestamp")
    @classmethod
    def utc_timestamp(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("A timezone offset is required")
        return value.astimezone(timezone.utc)


class RunBundle(StrictModel):
    schema_version: Literal[1] = 1
    run: Run
    elements: list[Element] = Field(min_length=1, max_length=10000)
    metrics: list[Metric] = Field(min_length=1, max_length=100)
    samples: list[Sample] = Field(max_length=250000)

    @model_validator(mode="after")
    def references(self):
        elements = {e.id for e in self.elements}
        metrics = {m.id for m in self.metrics}
        errors = []
        def invalid(location, value, message):
            errors.append({"type": "value_error", "loc": location, "input": value, "ctx": {"error": ValueError(message)}})
        for field, items in (("elements", self.elements), ("metrics", self.metrics)):
            ids = set()
            for i, item in enumerate(items):
                if item.id in ids:
                    invalid((field, i, 'id'), item.id, 'Duplicate ID')
                ids.add(item.id)
        seen = set()
        for i, sample in enumerate(self.samples):
            for field, known in (('element_id', elements), ('metric_id', metrics)):
                if getattr(sample, field) not in known:
                    invalid(('samples', i, field), getattr(sample, field), 'Unknown sample reference')
            key = (sample.element_id, sample.metric_id, sample.timestamp)
            if key in seen:
                invalid(('samples', i), sample.model_dump(), 'Duplicate sample key')
            seen.add(key)
        if errors:
            from pydantic import ValidationError
            raise ValidationError.from_exception_data(self.__class__.__name__, errors)
        return self
