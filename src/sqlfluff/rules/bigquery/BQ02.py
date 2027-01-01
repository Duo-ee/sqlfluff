"""Implementation of Rule BQ02."""

from typing import Optional, Union

from sqlfluff.core.rules import BaseRule, LintResult, RuleContext
from sqlfluff.core.rules.crawlers import SegmentSeekerCrawler
from sqlfluff.rules.bigquery._with_expression import (
    bare_variable_reference,
    parse_with_expression,
)


class Rule_BQ02(BaseRule):
    """Require or forbid a final variable in BigQuery ``WITH`` expressions.

    BigQuery's ``WITH`` expression can end with a bare variable, or with any
    other expression:

    .. code-block:: sql

        SELECT WITH(foo AS 1 + 2, bar AS foo * 2, bar) AS baz;

        -- is the same as

        SELECT WITH(foo AS 1 + 2, foo * 2) AS baz;

    This rule keeps that choice consistent. It only applies to the ``bigquery``
    dialect and is disabled by default. Set ``use_final_variable`` to ``True``,
    ``False`` or ``consistent`` to enable it.

    **Anti-pattern**

    Mixing both styles, or using the style the project has forbidden.

    .. code-block:: sql

        SELECT
            WITH(foo AS 1 + 2, bar AS foo * 2, bar) AS first_value,
            WITH(foo AS 1 + 2, foo * 2) AS second_value;

    **Best practice**

    Pick one style and use it for every ``WITH`` expression.

    .. code-block:: sql

        SELECT
            WITH(foo AS 1 + 2, bar AS foo * 2, bar) AS first_value,
            WITH(foo AS 3 + 4, bar AS foo * 2, bar) AS second_value;

    """

    name = "bigquery.use_final_variable"
    aliases = ()
    groups = ("all", "bigquery")
    config_keywords = ["use_final_variable"]
    crawl_behaviour = SegmentSeekerCrawler({"with_expression"})

    _target_dialects = ("bigquery",)

    def _eval(self, context: RuleContext) -> Optional[LintResult]:
        self.use_final_variable: Union[bool, str]

        policy = self.use_final_variable
        if policy in (None, "off", "None"):
            return None

        if context.dialect.name not in self._target_dialects:
            # ``with_expression`` is only defined in the bigquery dialect, so
            # the crawler cannot reach this rule elsewhere today. Keep the
            # guard (and test/rules/std_BQ02_test.py) so a future dialect that
            # grows the segment does not get flagged by accident.
            return None

        assignments, result = parse_with_expression(context.segment)
        if result is None:
            return LintResult(memory=context.memory)

        declared = {name for _, name, _ in assignments}
        final_variable = bare_variable_reference(result)
        uses_final_variable = bool(final_variable and final_variable[1] in declared)

        memory = context.memory
        if policy == "consistent":
            preferred = memory.get("preferred_final_variable_style")
            if preferred is None:
                memory["preferred_final_variable_style"] = uses_final_variable
                return LintResult(memory=memory)
            required = bool(preferred)
        elif policy is True:
            required = True
        elif policy is False:
            required = False
        else:
            return None

        if uses_final_variable == required:
            return LintResult(memory=memory)

        if required:
            description = (
                "WITH expression should end with a variable assigned in that "
                "expression."
            )
        else:
            description = (
                "WITH expression should not end with a variable; use the "
                "expression directly."
            )
        return LintResult(
            anchor=result,
            description=description,
            memory=memory,
        )
