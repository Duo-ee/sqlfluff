"""Tests for the bigquery BQ02 rule."""

from types import SimpleNamespace

from sqlfluff.core import Linter
from sqlfluff.rules.bigquery._with_expression import parse_with_expression
from sqlfluff.rules.bigquery.BQ02 import Rule_BQ02


def _rule(**kwargs) -> Rule_BQ02:
    """Build the rule with the final-variable policy enabled."""
    config = {"use_final_variable": True}
    config.update(kwargs)
    return Rule_BQ02(
        code="BQ02",
        description="Require or forbid a final variable in WITH expressions.",
        **config,
    )


def _context(dialect: str, segment=None) -> SimpleNamespace:
    """Build the part of a rule context BQ02 reads."""
    return SimpleNamespace(
        dialect=SimpleNamespace(name=dialect),
        segment=object() if segment is None else segment,
        memory={},
    )


def _with_expression(sql: str):
    """Parse ``sql`` and return its first WITH expression."""
    parsed = Linter(dialect="bigquery").parse_string(sql)
    assert parsed.tree is not None
    return next(parsed.tree.recursive_crawl("with_expression"))


class _SegmentWithoutBrackets:
    """Stand-in for a WITH expression the parser did not finish."""

    def get_child(self, name):
        """Return no bracketed child."""
        return None


def test_eval_ignores_a_with_expression_outside_bigquery():
    """The dialect guard keeps the rule off every other dialect."""
    # ``with_expression`` only exists in the bigquery dialect, so the guard
    # cannot be reached through a linter run. Exercise it directly.
    assert _rule()._eval(_context("postgres")) is None


def test_eval_is_a_noop_when_the_policy_is_off():
    """The rule is opt-in and does nothing by default."""
    assert _rule(use_final_variable="off")._eval(_context("bigquery")) is None


def test_eval_skips_a_with_expression_without_a_result():
    """An unfinished WITH expression is left for the parser to report."""
    result = _rule()._eval(_context("bigquery", _SegmentWithoutBrackets()))
    assert result is not None
    assert result.memory == {}


def test_eval_ignores_an_unknown_policy():
    """Unexpected config values are ignored rather than guessed at."""
    segment = _with_expression("SELECT WITH(a AS 1, a) AS x;")
    assert (
        _rule(use_final_variable="sometimes")._eval(_context("bigquery", segment))
        is None
    )


def test_parse_with_expression_without_brackets():
    """A WITH expression with no brackets yields no assignments."""
    assert parse_with_expression(_SegmentWithoutBrackets()) == ([], None)
