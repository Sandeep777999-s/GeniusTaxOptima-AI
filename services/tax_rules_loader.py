"""Loads and strictly validates configurable financial-year tax rule JSON files.

Adding a future financial year requires a verified JSON file inside `tax_rules/`
with official sources and `verification_status: "verified"`. Unverified or
missing years are rejected explicitly—rules are NEVER invented or silently reused.
"""

import json
from pathlib import Path
from typing import Any


def load_all_tax_rules(rules_dir: Path) -> dict[str, dict[str, Any]]:
    """Load and validate every `*.json` tax rule file sorted newest to oldest."""
    rules: dict[str, dict[str, Any]] = {}
    if not rules_dir.exists():
        raise FileNotFoundError(f"Tax rules directory not found: {rules_dir}")

    for file_path in sorted(rules_dir.glob("*.json"), reverse=True):
        with file_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        _validate_rule_schema(data, file_path.name)
        fy = data["financial_year"]
        rules[fy] = data

    if not rules:
        raise ValueError(f"No verified tax rule JSON files found in: {rules_dir}")

    return rules


def _validate_rule_schema(data: dict[str, Any], filename: str) -> None:
    """Reject incomplete, sourceless, or unverified financial-year rule files."""
    required_keys = [
        "financial_year",
        "assessment_year",
        "display_name",
        "verification_status",
        "legal_framework",
        "official_sources",
        "cess_rate",
        "deduction_limits",
        "old_regime",
        "new_regime",
    ]
    missing = [k for k in required_keys if k not in data]
    if missing:
        raise ValueError(f"Tax rule file '{filename}' is missing required keys: {missing}")

    if data.get("verification_status") != "verified":
        raise ValueError(
            f"Tax rule file '{filename}' is not verified "
            f"(verification_status={data.get('verification_status')!r}). "
            "Refusing to load unverified tax rules."
        )

    sources = data.get("official_sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError(
            f"Tax rule file '{filename}' must list at least one official source."
        )


def get_default_financial_year(rules: dict[str, dict[str, Any]]) -> str:
    """Return the FY marked `is_default: true`, or the newest loaded FY."""
    for fy, data in rules.items():
        if data.get("is_default"):
            return fy
    return next(iter(rules.keys()))


def get_tax_rule(rules: dict[str, dict[str, Any]], financial_year: str) -> dict[str, Any]:
    """Return the verified rule dictionary for `financial_year`.

    Raises KeyError if the year is missing—never silently falls back to another year.
    """
    if financial_year not in rules:
        raise KeyError(
            f"No verified tax rules configured for '{financial_year}'. "
            f"Available verified years: {', '.join(rules.keys())}"
        )
    return rules[financial_year]
