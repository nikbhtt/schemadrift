"""Value-level type inference.

CSV drops carry no types, so we infer them from the text the same way for
every file. That makes two snapshots comparable even when they come from
different tools (CSV today, SQLite tomorrow).

Types form two small lattices that both end in "string":
    boolean < integer < float < string
    date < datetime < string
Merging two types picks the smallest type that holds both.
"""

from __future__ import annotations

import re
from datetime import date, datetime

NULL_TOKENS = {"", "null", "none", "nan", "n/a", "na", "-"}
BOOL_TOKENS = {"true", "false", "yes", "no", "y", "n", "t", "f"}

_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?$")

TYPES = ("null", "boolean", "integer", "float", "date", "datetime", "string")
_NUMERIC = ("boolean", "integer", "float")
_TEMPORAL = ("date", "datetime")


def is_null(value) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and value != value:  # NaN
        return True
    return isinstance(value, str) and value.strip().lower() in NULL_TOKENS


def infer_type(value) -> str:
    """Return the narrowest type name for one value."""
    if is_null(value):
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "float"
    if isinstance(value, datetime):
        return "datetime"
    if isinstance(value, date):
        return "date"
    text = str(value).strip()
    low = text.lower()
    if low in BOOL_TOKENS:
        return "boolean"
    if _INT_RE.match(text):
        # Leading zeros ("00123") are identifiers such as PIN codes, not numbers.
        digits = text.lstrip("+-")
        if len(digits) > 1 and digits.startswith("0"):
            return "string"
        return "integer"
    if _FLOAT_RE.match(text):
        return "float"
    if _DATE_RE.match(text):
        try:
            date.fromisoformat(text)
            return "date"
        except ValueError:
            return "string"
    if _DT_RE.match(text):
        try:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
            return "datetime"
        except ValueError:
            return "string"
    return "string"


def merge_types(a: str, b: str) -> str:
    """Smallest type that can hold values of both types."""
    if a == b:
        return a
    if a == "null":
        return b
    if b == "null":
        return a
    if a in _NUMERIC and b in _NUMERIC:
        return _NUMERIC[max(_NUMERIC.index(a), _NUMERIC.index(b))]
    if a in _TEMPORAL and b in _TEMPORAL:
        return "datetime"
    return "string"


def is_widening(old: str, new: str) -> bool:
    """True when every old value still fits the new type (int -> float, date -> datetime, anything -> string)."""
    if old == new or old == "null":
        return True
    return merge_types(old, new) == new


SQL_TYPE_MAP = {
    "INT": "integer",
    "INTEGER": "integer",
    "BIGINT": "integer",
    "SMALLINT": "integer",
    "REAL": "float",
    "FLOAT": "float",
    "DOUBLE": "float",
    "NUMERIC": "float",
    "DECIMAL": "float",
    "BOOLEAN": "boolean",
    "BOOL": "boolean",
    "DATE": "date",
    "DATETIME": "datetime",
    "TIMESTAMP": "datetime",
    "TEXT": "string",
    "VARCHAR": "string",
    "CHAR": "string",
}


def normalise_sql_type(declared: str) -> str:
    base = re.split(r"[ (]", (declared or "").strip().upper(), maxsplit=1)[0]
    return SQL_TYPE_MAP.get(base, "string")
