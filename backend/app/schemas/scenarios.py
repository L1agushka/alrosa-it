from pydantic import BaseModel, ConfigDict, Field, model_validator


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    department: str | None = Field(None, min_length=1, max_length=255)
    ram: int | None = Field(None, ge=1, le=1048576, strict=True)
    minimum_ram: int | None = Field(None, ge=1, le=1048576, strict=True)
    software: str | None = Field(None, min_length=1, max_length=255)
    replacement: str | None = Field(None, min_length=1, max_length=255)
    confirm: str | None = Field(None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def paired(self):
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


class ScenarioResult(BaseModel):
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
    before: list[int]
    after: list[int]
    count: int
