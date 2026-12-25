"""Typed failures. `error_type` is what lands in spans.error_type."""


class TraceOpsError(Exception):
    error_type = "internal"
    recoverable = True


class SqlPolicyError(TraceOpsError):
    error_type = "sql_policy"


class EngineDeniedError(TraceOpsError):
    """SQLite itself refused (mode=ro, authorizer, VM step limit)."""

    error_type = "engine_denied"


class ToolIntegrityError(TraceOpsError):
    """Tool manifest drifted from its pinned hash (rug pull / poisoning)."""

    error_type = "tool_integrity"
    recoverable = False


class UnknownToolError(TraceOpsError):
    error_type = "unknown_tool"


class BadArgsError(TraceOpsError):
    error_type = "bad_args"


class BadToolOutputError(TraceOpsError):
    error_type = "bad_tool_output"


class BadPlanError(TraceOpsError):
    error_type = "bad_plan"
