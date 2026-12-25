"""Runtime limits. Every bound the agent enforces lives here, in one place."""

from __future__ import annotations

import os

from pydantic import BaseModel, Field


class Limits(BaseModel):
    max_retries: int = Field(2, ge=0, le=5, description="Consecutive failed steps tolerated before FAILED.")
    max_steps: int = Field(8, ge=1, le=50, description="Hard cap on planner turns per trace.")
    token_budget: int = Field(6000, ge=100, description="Hard tokens_in+tokens_out cap per trace.")
    history_token_cap: int = Field(800, ge=100, description="Max tokens of summarized history sent to the planner.")
    loop_threshold: int = Field(2, ge=2, description="Identical (tool,args) calls that count as a loop.")
    max_rows: int = Field(50, ge=1, le=1000)
    max_cell_chars: int = Field(500, ge=16)
    max_sql_chars: int = Field(2000, ge=64)
    sqlite_vm_steps: int = Field(200_000, ge=1000, description="SQLite VM ops before a query is aborted.")


class Pricing(BaseModel):
    """USD per 1M tokens. Defaults = Claude Opus 5.5 list price; override via env."""

    usd_per_mtok_in: float = float(os.getenv("TRACEOPS_USD_PER_MTOK_IN", "4.0"))
    usd_per_mtok_out: float = float(os.getenv("TRACEOPS_USD_PER_MTOK_OUT", "20.0"))

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        return round(tokens_in * self.usd_per_mtok_in / 1e6 + tokens_out * self.usd_per_mtok_out / 1e6, 8)
