from datetime import date

from schemadrift.infer import infer_type, is_widening, merge_types, normalise_sql_type


def test_scalar_inference():
    assert infer_type("42") == "integer"
    assert infer_type("-3.5e2") == "float"
    assert infer_type("2026-12-16") == "date"
    assert infer_type("2026-12-16T09:30:00Z") == "datetime"
    assert infer_type("yes") == "boolean"
    assert infer_type("N/A") == "null"
    assert infer_type("Gurugram") == "string"
    assert infer_type(date(2026, 1, 1)) == "date"


def test_leading_zero_and_bad_dates_are_strings():
    # PIN codes and account numbers with leading zeros must not become integers.
    assert infer_type("0110001") == "string"
    assert infer_type("0") == "integer"
    assert infer_type("2026-13-45") == "string"


def test_merge_lattice():
    assert merge_types("integer", "float") == "float"
    assert merge_types("boolean", "integer") == "integer"
    assert merge_types("date", "datetime") == "datetime"
    assert merge_types("integer", "date") == "string"
    assert merge_types("null", "float") == "float"


def test_widening_rules():
    assert is_widening("integer", "float")
    assert is_widening("date", "string")
    assert not is_widening("float", "integer")
    assert not is_widening("string", "date")


def test_sql_type_normalisation():
    assert normalise_sql_type("VARCHAR(20)") == "string"
    assert normalise_sql_type("bigint") == "integer"
    assert normalise_sql_type("DECIMAL(10,2)") == "float"
    assert normalise_sql_type("") == "string"
