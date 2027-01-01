"""Tests for the bigquery BQ03 rule."""

from types import SimpleNamespace

from sqlfluff.core import Linter
from sqlfluff.rules.bigquery._with_expression import (
    enclosing_scope,
    referenced_column_names,
)
from sqlfluff.rules.bigquery.BQ03 import Rule_BQ03


def _rule() -> Rule_BQ03:
    """Build the rule with its opt-in flag on."""
    return Rule_BQ03(
        code="BQ03",
        description="Avoid ambiguous WITH expression variable names.",
        prevent_ambiguous_variable_names=True,
    )


def _context(dialect: str, segment=None, parent_stack=()) -> SimpleNamespace:
    """Build the part of a rule context BQ03 reads."""
    return SimpleNamespace(
        dialect=SimpleNamespace(name=dialect),
        segment=object() if segment is None else segment,
        parent_stack=parent_stack,
    )


class _SegmentWithoutBrackets:
    """Stand-in for a WITH expression the parser did not finish."""

    def get_child(self, name):
        """Return no bracketed child."""
        return None


class _TypedSegment:
    """Minimal segment used to exercise scope lookup."""

    def __init__(self, segment_type: str):
        self._segment_type = segment_type

    def is_type(self, *segment_types: str) -> bool:
        """Return whether this stand-in matches one of the requested types."""
        return self._segment_type in segment_types


def test_eval_ignores_a_with_expression_outside_bigquery():
    """The dialect guard keeps the rule off every other dialect."""
    # ``with_expression`` only exists in the bigquery dialect, so the guard
    # cannot be reached through a linter run. Exercise it directly.
    assert _rule()._eval(_context("postgres")) is None


def test_eval_is_a_noop_when_the_flag_is_off():
    """The rule is opt-in and does nothing by default."""
    rule = _rule()
    rule.prevent_ambiguous_variable_names = False

    assert rule._eval(_context("bigquery")) is None


def test_eval_skips_a_with_expression_without_assignments():
    """An unfinished WITH expression is left for the parser to report."""
    assert _rule()._eval(_context("bigquery", _SegmentWithoutBrackets())) is None


def test_enclosing_scope_falls_back_to_the_file_root():
    """WITH expressions outside a SELECT still get a surrounding scope."""
    root = _TypedSegment("file")
    statement = _TypedSegment("statement")
    with_expression = _TypedSegment("with_expression")

    assert enclosing_scope(with_expression, (root, statement)) is root
    assert enclosing_scope(with_expression, ()) is with_expression


def test_referenced_column_names_skips_variable_refs_in_subqueries():
    """A subquery can use a WITH variable without treating it as a column."""
    parsed = Linter(dialect="bigquery").parse_string(
        "SELECT WITH(s AS STRUCT(1 AS f), (SELECT s.f FROM t)) AS z;"
    )
    assert parsed.tree is not None
    select = next(parsed.tree.recursive_crawl("select_statement"))
    assert "S" not in referenced_column_names(select)
