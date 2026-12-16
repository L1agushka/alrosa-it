from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Hardware(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    ram: int = Field(ge=0, le=1_000_000_000)
    cores: int = Field(ge=0, le=1_000_000_000)
    disk: int = Field(ge=0, le=1_000_000_000)


class Upgrade(BaseModel):
    model_config = ConfigDict(extra="forbid")
    station: str = Field(min_length=1, max_length=255)
    scope: Literal["single", "similar", "budget"] = "single"
    prices: Hardware
    targets: Hardware | None = None
    budget: int | None = Field(None, ge=0, le=10**12, strict=True)

    @model_validator(mode="after")
    def validate_scope(self):
        if self.scope == "budget" and (self.budget is None or self.targets):
            raise ValueError("Для подбора укажите бюджет без ручных порогов")
        if self.targets and max(self.targets.model_dump().values()) > 1048576:
            raise ValueError("Слишком большое значение характеристики")
        return self


class Scenario(BaseModel):
    upgrade: Upgrade | None = None
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    department: str | None = Field(None, min_length=1, max_length=255)
    ram: int | None = Field(None, ge=1, le=1048576, strict=True)
    minimum_ram: int | None = Field(None, ge=1, le=1048576, strict=True)
    software: str | None = Field(None, min_length=1, max_length=255)
    replacement: str | None = Field(None, min_length=1, max_length=255)
    confirm: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def paired(self):
        if self.upgrade:
            if self.ram or self.minimum_ram or self.software or self.replacement or self.department:
                raise ValueError("Модернизация рассчитывается отдельно")
            return self
        if bool(self.software) != bool(self.replacement) or not (self.ram or self.software or self.minimum_ram):
            raise ValueError("Укажите изменение оборудования, ПО или требований")
        if self.replacement and (";" in self.replacement or self.replacement.casefold() == self.software.casefold()):
            raise ValueError("Укажите одну другую программу")
        return self


class Transition(BaseModel):
    id: str
    before: int
    after: int
    reasons: list[str]
    hardware: Hardware | None = None
    cost: int | None = None


class UpgradePreview(BaseModel):
    required: Hardware
    proposed: Hardware
    os: str
    before: int
    after: int
    reasons: list[str]
    similar: int
    cost: int
    eligible: int


class ScenarioResult(BaseModel):
    upgrade: UpgradePreview | None = None
    before: list[int]
    after: list[int]
    changes: list[Transition]
    fingerprint: str
    saved_id: int | None = None


class ScenarioEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    options: Scenario
    price_kopecks: int | None = Field(None, strict=True, ge=0, le=100_000_000_000)

    @model_validator(mode="after")
    def preview_only(self):
        if self.options.confirm is not None:
            raise ValueError("Сравнение не подтверждает правки")
        return self


class ScenarioSummary(ScenarioEntry):
    upgrade_cost: int | None = None
    before: list[int]
    after: list[int]
    count: int
