"""Customer-uploaded mappings from a control or clause to cloud checks.

A mapping row says: "for this framework control, this cloud check is our evidence".

    framework,control_id,cloud,check_type,check_ref,note
    iso27001,A.8.15,aws,config_rule,cloudtrail-enabled,Logging must be on everywhere

Rows hold IDs and the customer's own words only. For ISO this is the only way to link a
change to resources, because OtterLight never stores ISO text. Every upload is validated
strictly: it's customer input that ends up in reports.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass

from ..frameworks import FRAMEWORKS

COLUMNS = ["framework", "control_id", "cloud", "check_type", "check_ref", "note"]
CLOUDS = {"aws", "azure", "gcp"}
CHECK_TYPES = {"securityhub_control", "config_rule", "resource_type",   # AWS
               "policy", "defender_recommendation",                      # Azure
               "scc_category", "org_policy"}                             # GCP
CONTROL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .()_:/-]{0,39}$")
CHECK_REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .()_:/+-]{0,127}$")
MAX_ROWS = 5000
MAX_NOTE = 280
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")   # spreadsheet formula injection


@dataclass(frozen=True)
class MappingRow:
    framework: str
    control_id: str
    cloud: str
    check_type: str
    check_ref: str
    note: str = ""


class MappingError(ValueError):
    pass


def load_mappings(text: str) -> list[MappingRow]:
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or [f.strip() for f in reader.fieldnames] != COLUMNS:
        raise MappingError(f"header must be exactly: {','.join(COLUMNS)}")
    rows, errors = [], []
    for n, raw in enumerate(reader, start=2):          # line 1 is the header
        if n - 1 > MAX_ROWS:
            raise MappingError(f"more than {MAX_ROWS} rows")
        if None in raw:
            errors.append(f"line {n}: too many columns")
            continue
        row = {k: (v or "").strip() for k, v in raw.items()}
        problem = _check(row)
        if problem:
            errors.append(f"line {n}: {problem}")
        else:
            rows.append(MappingRow(**row))
    if errors:
        raise MappingError("; ".join(errors[:20]) + (" ..." if len(errors) > 20 else ""))
    return rows


def _check(row: dict[str, str]) -> str:
    if row["framework"] not in FRAMEWORKS:
        return f"unknown framework {row['framework']!r}"
    if not CONTROL_ID.match(row["control_id"]):
        return "control_id must be 1-40 letters, digits or . ( ) _ : / -"
    if row["cloud"] not in CLOUDS:
        return f"cloud must be one of {sorted(CLOUDS)}"
    if row["check_type"] not in CHECK_TYPES:
        return f"check_type must be one of {sorted(CHECK_TYPES)}"
    if not CHECK_REF.match(row["check_ref"]):
        return "check_ref has characters that aren't allowed"
    if len(row["note"]) > MAX_NOTE:
        return f"note is longer than {MAX_NOTE} characters"
    if row["note"].startswith(FORMULA_START):
        return "note can't start with = + - @ (spreadsheet formula injection)"
    if any(ord(c) < 32 for c in row["note"]):
        return "note contains control characters"
    return ""
