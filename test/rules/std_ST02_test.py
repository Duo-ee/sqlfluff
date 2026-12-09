"""Execution regressions for ST02's SQLite boolean CASE simplification."""

import sqlite3
from contextlib import closing

import pytest

from sqlfluff.core import Linter


@pytest.mark.parametrize(
    "condition,simplify",
    [
        ("2", False),
        ("'abc'", False),
        ("value", False),
        ("abs(value)", False),
        ("CAST(value AS BOOLEAN)", False),
        ("(value)", False),
        ("(SELECT 2)", False),
        ("value IN (2) + 2", False),
        ("EXISTS(SELECT 1) + 2", False),
        pytest.param("value IN (2) -> '$'", False, id="json-in-result"),
        pytest.param("value ISNULL -> '$'", False, id="json-isnull-result"),
        ("TRUE + 2", False),
        ("(value = 2) + 2", False),
        ("value = 2", True),
        ("value IN (2)", True),
        ("EXISTS(SELECT 1)", True),
        ("NOT value", True),
        ("value AND 3", True),
        ("value OR 3", True),
        ("value IS NULL", True),
        ("value IS NOT NULL", True),
        ("value BETWEEN 1 AND 3", True),
        ("((value = 2))", True),
        ("TRUE", True),
        ("NULL", True),
        ("value LIKE '2'", True),
        ("value GLOB '2'", True),
        ("value ISNULL", True),
        ("value NOTNULL", True),
    ],
)
@pytest.mark.parametrize("negated", [False, True])
def test_st02_sqlite_boolean_results(condition, simplify, negated):
    """Preserve SQLite values and storage classes across the automatic fix."""
    if "->" in condition and sqlite3.sqlite_version_info < (3, 38, 0):
        pytest.skip("SQLite JSON operators require SQLite 3.38.0")
    then, otherwise = ("FALSE", "TRUE") if negated else ("TRUE", "FALSE")
    sql = (
        f"SELECT CASE WHEN {condition} THEN {then} ELSE {otherwise} END AS result "
        "FROM input_values"
    )
    linted = Linter(dialect="sqlite", rules=["ST02"]).lint_string(sql, fix=True)
    assert all(violation.rule_code() == "ST02" for violation in linted.violations)
    fixed = linted.fix_string()[0]
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("CREATE TABLE input_values(value)")
        connection.executemany(
            "INSERT INTO input_values VALUES (?)",
            [(None,), (0,), (2,), (-3,), ("abc",), ("2",), (b"2",)],
        )
        before = connection.execute(
            f"SELECT result, typeof(result) FROM ({sql})"
        ).fetchall()
        after = connection.execute(
            f"SELECT result, typeof(result) FROM ({fixed})"
        ).fetchall()
    assert before == after
    assert (fixed != sql) == (simplify or negated)
