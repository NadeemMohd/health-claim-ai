"""
Deterministic evaluation of general health-condition rules.

Why deterministic? Threshold checks such as "HbA1c < 44 mmol/mol" must be exact, repeatable and
auditable. The LLM only *extracts* values from the GP letter; the comparison is done here in code.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# Canonical marker names and the aliases the extractor might return.
MARKER_ALIASES = {
    "hba1c": {"hba1c", "glycatedhaemoglobin", "glycatedhemoglobin", "a1c", "haemoglobina1c"},
    "systolicbp": {"systolicbp", "systolic", "sbp", "systolicbloodpressure"},
    "diastolicbp": {"diastolicbp", "diastolic", "dbp", "diastolicbloodpressure"},
    "bmi": {"bmi", "bodymassindex"},
    "egfr": {"egfr", "estimatedglomerularfiltrationrate"},
    "totalcholesterol": {"totalcholesterol", "cholesterol", "serumcholesterol", "tc"},
}


def _norm(text: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def canonical_marker(name: Optional[str]) -> str:
    n = _norm(name)
    for canonical, aliases in MARKER_ALIASES.items():
        if n in aliases:
            return canonical
    return n


def _norm_unit(unit: Optional[str]) -> str:
    raw = (unit or "").strip().lower().replace("²", "2")
    if raw in {"%", "percent"}:
        return "percent"
    return _norm(raw)


def convert_value(marker: str, value: float, from_unit: Optional[str], to_unit: Optional[str]) -> Optional[float]:
    """Convert units where a safe, well-known conversion exists. Returns None if not convertible."""
    f, t = _norm_unit(from_unit), _norm_unit(to_unit)
    if not t or not f or f == t:
        return value
    if marker == "hba1c" and f == "percent" and t == "mmolmol":
        # IFCC (mmol/mol) = (DCCT % - 2.15) x 10.929
        return round((value - 2.15) * 10.929, 1)
    return None


def condition_matches_rule(condition: Dict[str, Any], rule: Dict[str, Any]) -> Optional[str]:
    """Confirm that a retrieved rule really applies to an extracted condition. Returns the match basis or None."""
    icd = (condition.get("icd10_code") or "").upper().replace(" ", "")
    prefix = (rule.get("icd10_prefix") or "").upper().replace(" ", "")
    if icd and prefix and icd.startswith(prefix):
        return f"ICD-10 {icd} starts with {prefix}"

    names = {_norm(condition.get("name")), _norm(condition.get("normalized_name"))} - {""}
    rule_names = {_norm(rule.get("condition_name"))}
    rule_names |= {_norm(s) for s in (rule.get("synonyms") or "").split(";")}
    rule_names -= {""}
    if names & rule_names:
        return "condition name/synonym match"
    return None


def _compare(op: str, observed: float, threshold: Optional[float], threshold_max: Optional[float]) -> bool:
    if op == "<":
        return observed < threshold
    if op == "<=":
        return observed <= threshold
    if op == ">":
        return observed > threshold
    if op == ">=":
        return observed >= threshold
    if op == "==":
        return observed == threshold
    if op == "between":
        return threshold <= observed <= threshold_max
    raise ValueError(f"Unsupported operator {op}")


def evaluate_rule(rule: Dict[str, Any], condition: Dict[str, Any], observations: List[Dict[str, Any]], match_basis: str) -> Dict[str, Any]:
    result = {
        "rule_id": rule["rule_id"],
        "condition": condition.get("normalized_name") or condition.get("name"),
        "rule_condition": rule.get("condition_name"),
        "match_basis": match_basis,
        "marker": rule.get("marker"),
        "operator": rule.get("operator"),
        "threshold": rule.get("threshold"),
        "threshold_max": rule.get("threshold_max"),
        "unit": rule.get("unit"),
        "observed_value": None,
        "observed_unit": None,
        "outcome_if_triggered": rule.get("outcome"),
        "rule_text": rule.get("rule_text"),
        "status": "NOT_TRIGGERED",
    }
    op = rule.get("operator")
    if op == "present":
        result["status"] = "TRIGGERED"
        return result

    marker = canonical_marker(rule.get("marker"))
    matching = [o for o in observations if canonical_marker(o.get("marker")) == marker and o.get("value") is not None]
    if not matching:
        result["status"] = "MARKER_NOT_REPORTED"
        return result

    # Use the most recent measurement where dates exist, otherwise the last one reported.
    matching.sort(key=lambda o: o.get("measured_date") or "")
    obs = matching[-1]
    value = convert_value(marker, float(obs["value"]), obs.get("unit"), rule.get("unit"))
    result["observed_value"], result["observed_unit"] = obs["value"], obs.get("unit")
    if value is None:
        result["status"] = "UNIT_MISMATCH"
        return result
    if value != obs["value"]:
        result["converted_value"] = value

    result["status"] = "TRIGGERED" if _compare(op, value, rule.get("threshold"), rule.get("threshold_max")) else "NOT_TRIGGERED"
    return result


def evaluate_all(conditions: List[Dict[str, Any]], observations: List[Dict[str, Any]],
                 candidates_by_condition: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Evaluate every retrieved candidate rule against its condition.

    candidates_by_condition maps the extracted condition name to the rules returned by Azure AI Search.
    Rules that search returned but that do not deterministically match are reported as unconfirmed.
    """
    evaluated, unconfirmed, seen = [], [], set()
    by_name = {(c.get("normalized_name") or c.get("name")): c for c in conditions}
    for cond_name, rules in candidates_by_condition.items():
        condition = by_name.get(cond_name, {"name": cond_name})
        for rule in rules:
            basis = condition_matches_rule(condition, rule)
            key = (rule["rule_id"], cond_name)
            if key in seen:
                continue
            seen.add(key)
            if basis:
                evaluated.append(evaluate_rule(rule, condition, observations, basis))
            else:
                unconfirmed.append({"rule_id": rule["rule_id"], "rule_condition": rule.get("condition_name"),
                                    "extracted_condition": cond_name})
    return {"evaluated": evaluated, "unconfirmed_candidates": unconfirmed}


def deterministic_outcome(evaluated: List[Dict[str, Any]]) -> Optional[str]:
    """DECLINE if any NOT_COVERED rule triggered; REFER if any REFER rule triggered or a unit could not be compared."""
    triggered = [r for r in evaluated if r["status"] == "TRIGGERED"]
    if any(r["outcome_if_triggered"] == "NOT_COVERED" for r in triggered):
        return "DECLINE"
    if any(r["outcome_if_triggered"] == "REFER" for r in triggered) or any(r["status"] == "UNIT_MISMATCH" for r in evaluated):
        return "REFER"
    return None
