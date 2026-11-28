"""Validate versioned feasibility evidence reports.

The validator checks a public JSON contract. It does not simulate trading,
score profitability, or approve an account.
"""

from research.evidence.contract import (
    DISCLAIMER,
    SCHEMA_VERSION,
    ContractError,
    compare_configurations,
    load_report_path,
    load_report_text,
    validate_report,
)

__all__ = [
    "DISCLAIMER",
    "SCHEMA_VERSION",
    "ContractError",
    "compare_configurations",
    "load_report_path",
    "load_report_text",
    "validate_report",
]
