from datetime import date as Date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner: str = Field(default="", max_length=100)
    criteria: str | None = Field(default=None, max_length=280)
    status: Literal["К выполнению", "В работе", "Ждёт проверки", "Проверено"] = "К выполнению"
    date: Date | None = None

    @field_validator("date", mode="before")
    @classmethod
    def check_date(cls, value):
        if value is None or value == "":
            return None
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError("Укажите дату в формате ГГГГ-ММ-ДД")
        return Date.fromisoformat(value)


class PlanUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0, strict=True)
    tasks: dict[Annotated[str, Field(min_length=1, max_length=1500)], Task] = Field(max_length=2000)


class PlanView(PlanUpdate):
    editable: bool
