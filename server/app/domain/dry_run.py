from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class DryRunRequest(BaseModel):
    data_source: Literal["SYNTHETIC", "HISTORICAL"] = "SYNTHETIC"
    input: Dict[str, Any] = Field(default_factory=dict)
    historical_run_id: Optional[str] = None

    @model_validator(mode="after")
    def require_historical_run(self) -> "DryRunRequest":
        if self.data_source == "HISTORICAL" and not self.historical_run_id:
            raise ValueError("使用历史运行数据时必须选择历史运行实例")
        return self


class GovernanceDemoRequest(DryRunRequest):
    delete_node_id: Optional[str] = None
