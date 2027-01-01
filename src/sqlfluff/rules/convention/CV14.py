"""Implementation of Rule CV14."""

from typing import Optional

from sqlfluff.core.parser import BaseSegment
from sqlfluff.core.rules import BaseRule, EvalResultType, LintResult, RuleContext
from sqlfluff.core.rules.crawlers import RootOnlyCrawler

_IDENTIFIER_TYPES = ("naked_identifier", "quoted_identifier")
_COMMENT_STATEMENT_TYPES = ("comment_clause", "comment_statement")
_INLINE_COMMENT_TYPES = ("comment_clause", "comment_equals_clause")


class Rule_CV14(BaseRule):
    """``CREATE TABLE`` and column changes should include comments.

    This rule checks that tables and columns created or modified in a file
    have a comment. Inline ``COMMENT`` clauses, Snowflake ``COMMENT =``,
    MySQL table ``COMMENT =``, Databricks ``COMMENT``, BigQuery
    ``OPTIONS(description=...)``, and same-file ``COMMENT ON TABLE`` /
    ``COMMENT ON COLUMN`` statements all count.

    SQLFluff lints files independently, so a ``COMMENT ON`` statement in
    another file is not visible. ``COMMENT ON ... IS NULL`` and empty
    strings do not count as documentation.

    This convention is opinionated, so the rule is **disabled by default**.
    Enable it with ``force_enable = True``:

    .. code-block:: cfg

        [sqlfluff:rules:convention.ddl_comments]
        force_enable = True

    **Anti-pattern**

    Creating a table or column without a comment.

    .. code-block:: sql

        CREATE TABLE employees (
            employee_id INT,
            first_name VARCHAR(50)
        );

        ALTER TABLE employees
        ADD COLUMN department_id INT;

    **Best practice**

    Document the table and each column, either inline or with ``COMMENT ON``
    in the same file.

    .. code-block:: sql

        CREATE TABLE employees (
            employee_id INT COMMENT 'Unique identifier for each employee',
            first_name VARCHAR(50) COMMENT 'First name of the employee'
        ) COMMENT = 'Employee table containing basic employee details';

        ALTER TABLE employees
        ADD COLUMN department_id INT COMMENT 'Department the employee belongs to';
    """

    name = "convention.ddl_comments"
    aliases: tuple[str, ...] = ()
    groups: tuple[str, ...] = ("all", "convention")
    config_keywords = ["force_enable"]
    crawl_behaviour = RootOnlyCrawler()

    def _eval(self, context: RuleContext) -> EvalResultType:
        """Require comments on created tables and added or modified columns."""
        self.force_enable: bool

        if not self.force_enable:
            return None

        if not context.segment.is_type("file"):  # pragma: no cover
            return None

        commented_tables, commented_columns = self._collect_comment_on(context.segment)
        results: list[LintResult] = []

        for create_stmt in context.segment.recursive_crawl(
            "create_table_statement", "create_table_as_statement"
        ):
            results.extend(
                self._check_create_table(
                    create_stmt, commented_tables, commented_columns
                )
            )

        for alter_stmt in context.segment.recursive_crawl("alter_table_statement"):
            results.extend(self._check_alter_table(alter_stmt, commented_columns))

        return results or None

    def _check_create_table(
        self,
        create_stmt: BaseSegment,
        commented_tables: set[str],
        commented_columns: set[tuple[str, str]],
    ) -> list[LintResult]:
        """Flag a CREATE TABLE whose table or columns lack comments."""
        table_ref = create_stmt.get_child("table_reference")
        table_name = self._last_identifier_name(table_ref) if table_ref else None
        results: list[LintResult] = []

        if not self._create_table_has_comment(create_stmt) and not (
            table_name and table_name in commented_tables
        ):
            results.append(
                LintResult(
                    anchor=table_ref or create_stmt,
                    description="CREATE TABLE is missing a table comment.",
                )
            )

        for column_def, has_comment in self._iter_create_table_columns(create_stmt):
            column_name = self._first_identifier_name(column_def)
            if has_comment:
                continue
            if (
                table_name
                and column_name
                and (table_name, column_name) in (commented_columns)
            ):
                continue
            results.append(
                LintResult(
                    anchor=self._first_identifier(column_def) or column_def,
                    description=(
                        f"Column {column_name!r} is missing a comment."
                        if column_name
                        else "Column is missing a comment."
                    ),
                )
            )

        return results

    def _check_alter_table(
        self,
        alter_stmt: BaseSegment,
        commented_columns: set[tuple[str, str]],
    ) -> list[LintResult]:
        """Flag ADD/MODIFY/CHANGE COLUMN and ALTER COLUMN TYPE without comments."""
        table_ref = alter_stmt.get_child("table_reference")
        table_name = self._last_identifier_name(table_ref) if table_ref else None
        results: list[LintResult] = []

        for column_def in alter_stmt.recursive_crawl("column_definition"):
            column_name = self._first_identifier_name(column_def)
            if self._segment_has_inline_comment(column_def):
                continue
            if (
                table_name
                and column_name
                and (table_name, column_name) in (commented_columns)
            ):
                continue
            results.append(
                LintResult(
                    anchor=self._first_identifier(column_def) or column_def,
                    description="Added or modified column is missing a comment.",
                )
            )

        for action in alter_stmt.recursive_crawl(
            "alter_table_action_segment", "alter_table_table_column_action"
        ):
            column_ref = self._altered_column_reference(action)
            if column_ref is None:
                continue
            column_name = self._last_identifier_name(column_ref)
            if self._segment_has_inline_comment(action):
                continue
            if (
                table_name
                and column_name
                and (table_name, column_name) in (commented_columns)
            ):
                continue
            results.append(
                LintResult(
                    anchor=column_ref,
                    description="Added or modified column is missing a comment.",
                )
            )

        return results

    def _iter_create_table_columns(
        self, create_stmt: BaseSegment
    ) -> list[tuple[BaseSegment, bool]]:
        """Yield CREATE TABLE columns and whether each has an inline comment.

        Some dialects, such as Snowflake, place the column ``COMMENT`` clause
        beside ``column_definition`` rather than inside it.
        """
        columns: list[tuple[BaseSegment, bool]] = []
        bracketed = create_stmt.get_child("bracketed")
        if bracketed is None:
            # CREATE TABLE AS / LIKE have no column list. Keep a fallback in
            # case a dialect places column definitions outside brackets.
            for column_def in create_stmt.recursive_crawl(
                "column_definition"
            ):  # pragma: no cover
                columns.append(
                    (column_def, self._segment_has_inline_comment(column_def))
                )
            return columns

        children = list(bracketed.segments)
        for idx, child in enumerate(children):
            if not child.is_type("column_definition"):
                continue
            has_comment = self._segment_has_inline_comment(
                child
            ) or self._following_sibling_has_comment(children, idx)
            columns.append((child, has_comment))
        return columns

    @classmethod
    def _following_sibling_has_comment(
        cls, siblings: list[BaseSegment], start_idx: int
    ) -> bool:
        """Return True if a comment clause follows this column before the next one."""
        for sibling in siblings[start_idx + 1 :]:
            if sibling.is_meta or not sibling.raw.strip() or sibling.is_type("comma"):
                continue
            if sibling.is_type("column_definition", "table_constraint"):
                return False
            if sibling.is_type(*_INLINE_COMMENT_TYPES) and cls._comment_clause_has_text(
                sibling
            ):
                return True
        return False

    def _collect_comment_on(
        self, file_seg: BaseSegment
    ) -> tuple[set[str], set[tuple[str, str]]]:
        """Collect table and column names documented by COMMENT ON statements."""
        commented_tables: set[str] = set()
        commented_columns: set[tuple[str, str]] = set()

        for stmt in file_seg.recursive_crawl(*_COMMENT_STATEMENT_TYPES):
            if not self._is_comment_on_statement(stmt):
                continue
            if not self._comment_statement_has_text(stmt):
                continue

            keywords = [
                seg.raw_upper for seg in stmt.segments if seg.is_type("keyword")
            ]
            if "COLUMN" in keywords:
                column_ref = stmt.get_child("column_reference") or stmt.get_child(
                    "object_reference"
                )
                names = self._identifier_names(column_ref) if column_ref else []
                if len(names) >= 2:
                    commented_columns.add((names[-2], names[-1]))
            elif "TABLE" in keywords:
                table_ref = stmt.get_child("table_reference") or stmt.get_child(
                    "object_reference"
                )
                table_name = (
                    self._last_identifier_name(table_ref) if table_ref else None
                )
                if table_name:
                    commented_tables.add(table_name)

        return commented_tables, commented_columns

    @staticmethod
    def _is_comment_on_statement(stmt: BaseSegment) -> bool:
        """Return True for COMMENT ON ... statements, not inline COMMENT clauses."""
        return any(
            seg.is_type("keyword") and seg.raw_upper == "ON" for seg in stmt.segments
        )

    @classmethod
    def _comment_statement_has_text(cls, stmt: BaseSegment) -> bool:
        """Return True when COMMENT ON assigns a non-empty string."""
        literals = list(stmt.recursive_crawl("quoted_literal"))
        return any(cls._literal_has_text(lit) for lit in literals)

    @classmethod
    def _create_table_has_comment(cls, create_stmt: BaseSegment) -> bool:
        """Return True when CREATE TABLE itself carries a table comment."""
        children = list(create_stmt.segments)
        for idx, child in enumerate(children):
            if child.is_type(*_INLINE_COMMENT_TYPES) and cls._comment_clause_has_text(
                child
            ):
                return True
            if child.is_type("options_segment") and cls._options_has_description(child):
                return True
            if child.raw_upper == "COMMENT" and cls._following_literal_has_text(
                children, idx
            ):
                return True
        return False

    @classmethod
    def _segment_has_inline_comment(cls, segment: BaseSegment) -> bool:
        """Return True when a column or action has an inline comment."""
        for child in segment.recursive_crawl(*_INLINE_COMMENT_TYPES):
            if cls._comment_clause_has_text(child):
                return True
        for props in segment.recursive_crawl("column_properties_segment"):
            if any(
                grandchild.raw_upper == "COMMENT" for grandchild in props.segments
            ) and cls._comment_clause_has_text(props):
                return True
        for options in segment.recursive_crawl("options_segment"):
            if cls._options_has_description(options):
                return True
        return False

    @classmethod
    def _comment_clause_has_text(cls, segment: BaseSegment) -> bool:
        """Return True when a comment segment contains a non-empty literal."""
        return any(
            cls._literal_has_text(lit)
            for lit in segment.recursive_crawl("quoted_literal")
        )

    @classmethod
    def _options_has_description(cls, options: BaseSegment) -> bool:
        """Return True for BigQuery OPTIONS(description='...')."""
        children = [
            child
            for child in options.recursive_crawl_all()
            if not child.is_meta and child.raw.strip()
        ]
        for idx, child in enumerate(children):
            if child.raw_upper == "DESCRIPTION" and cls._following_literal_has_text(
                children, idx
            ):
                return True
        return False

    @classmethod
    def _following_literal_has_text(
        cls, segments: list[BaseSegment], start_idx: int
    ) -> bool:
        """Return True if a non-empty quoted literal follows ``start_idx``."""
        for child in segments[start_idx + 1 :]:
            if child.is_meta or not child.raw.strip():
                continue
            if child.is_type("quoted_literal"):
                return cls._literal_has_text(child)
            if child.raw == "=" or child.is_type("comparison_operator"):
                continue
            break  # pragma: no cover
        return False  # pragma: no cover

    @staticmethod
    def _literal_has_text(literal: BaseSegment) -> bool:
        """Return True when a quoted literal is not empty or whitespace."""
        raw = literal.raw
        if len(raw) >= 2 and raw[0] in {"'", '"'} and raw[-1] == raw[0]:
            return bool(raw[1:-1].strip())
        return bool(raw.strip())  # pragma: no cover

    @staticmethod
    def _altered_column_reference(action: BaseSegment) -> Optional[BaseSegment]:
        """Return the column changed by ADD COLUMN or ALTER COLUMN TYPE."""
        keywords = [seg.raw_upper for seg in action.segments if seg.is_type("keyword")]
        column_ref = action.get_child("column_reference")
        if column_ref is None:
            return None
        if "ADD" in keywords and action.get_child("data_type"):
            return column_ref
        if "MODIFY" in keywords and action.get_child("data_type"):
            return column_ref
        if "ALTER" in keywords and "TYPE" in keywords:
            return column_ref
        return None

    @staticmethod
    def _identifier_names(segment: Optional[BaseSegment]) -> list[str]:
        """Return normalised identifier names under ``segment``."""
        if segment is None:  # pragma: no cover
            return []
        return [
            ident.raw_normalized()
            for ident in segment.recursive_crawl(*_IDENTIFIER_TYPES)
        ]

    @classmethod
    def _first_identifier(cls, segment: BaseSegment) -> Optional[BaseSegment]:
        """Return the first identifier segment under ``segment``."""
        return next(segment.recursive_crawl(*_IDENTIFIER_TYPES), None)

    @classmethod
    def _first_identifier_name(cls, segment: BaseSegment) -> Optional[str]:
        """Return the first identifier name under ``segment``."""
        ident = cls._first_identifier(segment)
        return ident.raw_normalized() if ident else None

    @classmethod
    def _last_identifier_name(cls, segment: Optional[BaseSegment]) -> Optional[str]:
        """Return the last identifier name under ``segment``."""
        names = cls._identifier_names(segment)
        return names[-1] if names else None
