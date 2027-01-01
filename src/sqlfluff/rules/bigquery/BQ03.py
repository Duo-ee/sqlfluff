"""Implementation of Rule BQ03."""

from sqlfluff.core.rules import BaseRule, EvalResultType, LintResult, RuleContext
from sqlfluff.core.rules.crawlers import SegmentSeekerCrawler
from sqlfluff.rules.bigquery._with_expression import (
    enclosing_scope,
    parse_with_expression,
    referenced_column_names,
)


class Rule_BQ03(BaseRule):
    """Avoid ambiguous variable names in BigQuery ``WITH`` expressions.

    A ``WITH`` expression variable may reuse a column name. Inside the
    assignment the name still refers to the column; after the assignment it
    refers to the variable. Duplicate variable names in one ``WITH`` expression
    are also invalid.

    This rule flags those cases. SQLFluff has no table schema, so a column is
    treated as known when the same statement refers to it. ``SELECT *`` does
    not reveal column names, so a collision that is only visible in the catalog
    is left open.

    This rule only applies to the ``bigquery`` dialect and is disabled by
    default. Enable it with ``prevent_ambiguous_variable_names = True``.

    **Anti-pattern**

    A variable reuses a column name, or the same variable is assigned twice.

    .. code-block:: sql

        SELECT
            WITH(
                id AS CONCAT(FORMAT_DATE('%m-%d', sale_date), id),
                id
            ) AS new_id
        FROM t_sales;

        SELECT WITH(a AS 1, a AS 2, a) AS x;

    **Best practice**

    Give each variable a name that is unique in the expression and distinct
    from the columns the query reads.

    .. code-block:: sql

        SELECT
            WITH(
                sale_id AS CONCAT(FORMAT_DATE('%m-%d', sale_date), id),
                sale_id
            ) AS new_id
        FROM t_sales;

    """

    name = "bigquery.ambiguous_with_variables"
    aliases = ()
    groups = ("all", "bigquery")
    config_keywords = ["prevent_ambiguous_variable_names"]
    crawl_behaviour = SegmentSeekerCrawler({"with_expression"})

    _target_dialects = ("bigquery",)

    def _eval(self, context: RuleContext) -> EvalResultType:
        self.prevent_ambiguous_variable_names: bool

        if not self.prevent_ambiguous_variable_names:
            return None

        if context.dialect.name not in self._target_dialects:
            # ``with_expression`` is only defined in the bigquery dialect, so
            # the crawler cannot reach this rule elsewhere today. Keep the
            # guard (and test/rules/std_BQ03_test.py) so a future dialect that
            # grows the segment does not get flagged by accident.
            return None

        assignments, _ = parse_with_expression(context.segment)
        if not assignments:
            return None

        results: list[LintResult] = []
        seen: set[str] = set()
        scope = enclosing_scope(context.segment, context.parent_stack)
        column_names = referenced_column_names(scope)

        for name_segment, name, _ in assignments:
            if name in seen:
                results.append(
                    LintResult(
                        anchor=name_segment,
                        description=(
                            f"WITH expression variable {name_segment.raw!r} is "
                            "assigned more than once."
                        ),
                    )
                )
                continue
            seen.add(name)
            if name in column_names:
                results.append(
                    LintResult(
                        anchor=name_segment,
                        description=(
                            f"WITH expression variable {name_segment.raw!r} "
                            "shares a name with a column referenced in this "
                            "statement."
                        ),
                    )
                )

        return results or None
