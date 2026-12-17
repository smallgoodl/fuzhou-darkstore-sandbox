from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

Nonnegative = Annotated[float, Field(ge=0, le=1e8)]
Positive = Annotated[float, Field(gt=0, le=1e7)]
Percent = Annotated[float, Field(ge=0, le=100)]
Mode = Literal["auto", "demo_snapshot", "live_amap"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Inputs(Model):
    area_sqm: Positive = 360
    rent_per_sqm_month: Nonnegative = 58
    daily_orders: Nonnegative = 1500
    avg_ticket_yuan: Positive = 56
    gross_margin_pct: Percent = 24.5
    spoilage_rate_pct: Percent = 3.2
    pick_pack_cost_per_order: Nonnegative = 2.4
    base_delivery_fee: Nonnegative = 4.2
    extra_km_subsidy: Nonnegative = 0.85
    fixed_staff_utilities_month: Nonnegative = Field(
        72000, description="每月仓内固定人工、冷库冷链电费、设备折旧摊销及杂费（元），不含租金与干线补货")
    replenishment_cost_per_km: Nonnegative = 3.5
    capex_wan: Positive = 52
    cannibalization_deduction_pct: Percent | None = None
    net_incremental: bool = True
    weather_stress_mode: bool = False


class Scenario(Model):
    data_mode: Mode = "auto"
    site_id: str = "site_dongerhuan"
    max_riding_min: float = Field(25, gt=0, le=120)
    overrides: Inputs = Field(default_factory=Inputs)
    weather_stress_mode: bool | None = None
    net_incremental: bool | None = None


class MonteCarlo(Scenario):
    seed: int = Field(20261227, ge=0, le=2**63-1)
    iterations: int = Field(1000, ge=1, le=100000)
    compare_all: bool = False


class Score(Scenario):
    weights: dict[Literal["demand", "access", "competition", "economics"], Nonnegative] = Field(
        default_factory=lambda: dict(demand=30, access=20, competition=20, economics=30))

    @model_validator(mode="after")
    def positive_weights(self):
        if sum(self.weights.values()) <= 0:
            raise ValueError("评分权重合计须为正")
        return self


class Compare(Score):
    site_a_id: str = Field(min_length=1)
    site_b_id: str = Field(min_length=1)

    @model_validator(mode="after")
    def different_sites(self):
        if self.site_a_id == self.site_b_id:
            raise ValueError("请选择两个不同的候选仓")
        return self


class Portfolio(Scenario):
    k_stores: int = Field(2, ge=1, le=14)
    exact_k: bool = True
    max_monthly_rent_budget: float = Field(60000, ge=0, le=1e9)
    coverage_weight: float = Field(1, ge=0, le=100)
    profit_weight: float = Field(.5, ge=0, le=100)
    overlap_weight: float = Field(.7, ge=0, le=100)


class Question(Portfolio):
    question: str = Field(min_length=1, max_length=3000)


class Report(Portfolio):
    format: Literal["markdown", "html"] = "markdown"


class WebConfig(Model):
    key: SecretStr | None = Field(None, max_length=256)
    prefer_mcp: bool = True


class Config(WebConfig):
    js_key: SecretStr | None = Field(None, max_length=256)
    js_security_code: SecretStr | None = Field(None, max_length=256)
    llm_api_key: SecretStr | None = Field(None, max_length=1024)
    llm_base_url: str | None = Field(None, max_length=512)
    llm_model: str | None = Field(None, max_length=128)


class Geocode(Model):
    address: str = Field(min_length=1, max_length=200)
    city: str = Field("福州", min_length=1, max_length=50)


class Sync(WebConfig):
    radius: int = Field(3000, ge=100, le=50000)
    max_communities: int = Field(14, ge=1, le=14)


class Custom(Model):
    use_live_amap: bool = True
    data_mode: Mode = "auto"
    name: str = Field(min_length=1, max_length=80)
    address: str = Field("", max_length=200)
    positioning: str = "自定义候选仓"
    lng: float = Field(ge=118, le=120.7)
    lat: float = Field(ge=25, le=27)
    area_sqm: Positive = 360
    rent_per_sqm_month: Nonnegative = 58
    capex_wan: Positive = 52
    avg_ticket_yuan: Positive = 56
    truck_access_score: Percent = 75


class Health(Model):
    status: str
    data_mode: str
    amap_configured: bool
    llm_configured: bool
    has_js_key: bool
    prefer_mcp: bool


class Reply(Model):
    answer: str
    tool_trace: list[str]
    engine: str
    data_mode: str
    warnings: list[str]
    highlights: list[dict] = Field(default_factory=list)


class Solution(Model):
    status: str
    elapsed_ms: float
    best: dict | None
    combinations: list[dict]
    data_mode: str
    message: str
