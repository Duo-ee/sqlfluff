"""Helpers for inspecting BigQuery ``WITH`` expressions."""

from typing import Optional

from sqlfluff.core.parser import BaseSegment

_IDENTIFIER_TYPES = ("naked_identifier", "quoted_identifier")
_IGNORED_TYPES = ("whitespace", "newline", "indent", "dedent")


def identifier_name(segment: BaseSegment) -> str:
    """Return the case-insensitive name of a BigQuery identifier.

    BigQuery treats ``a``, ``A`` and ```a``` as the same name.
    """
    return segment.raw_upper.strip("`")


def parse_with_expression(
    with_expression: BaseSegment,
) -> tuple[list[tuple[BaseSegment, str, BaseSegment]], Optional[BaseSegment]]:
    """Split a ``WITH`` expression into assignments and the result expression.

    ``WITH(a AS 1, b AS a + 1, b)`` yields assignments for ``a`` and ``b``,
    then the result expression ``b``.
    """
    bracketed = with_expression.get_child("bracketed")
    if not bracketed:
        return [], None

    assignments: list[tuple[BaseSegment, str, BaseSegment]] = []
    result: Optional[BaseSegment] = None
    pending_segment: Optional[BaseSegment] = None
    pending_name: Optional[str] = None

    for child in bracketed.get_children(*_IDENTIFIER_TYPES, "expression"):
        if not child.is_type("expression"):
            pending_segment = child
            pending_name = identifier_name(child)
            continue
        if pending_segment is not None and pending_name is not None:
            assignments.append((pending_segment, pending_name, child))
            pending_segment = None
            pending_name = None
        else:
            result = child

    return assignments, result


def bare_variable_reference(
    expression: BaseSegment,
) -> Optional[tuple[BaseSegment, str]]:
    """Return the identifier if ``expression`` is a single unqualified name."""
    children = [
        child
        for child in expression.segments
        if not child.is_meta and not child.is_type(*_IGNORED_TYPES)
    ]
    if len(children) != 1 or not children[0].is_type("column_reference"):
        return None

    identifiers = children[0].get_children(*_IDENTIFIER_TYPES)
    if len(identifiers) != 1:
        return None
    return identifiers[0], identifier_name(identifiers[0])


def enclosing_scope(
    context_segment: BaseSegment, parent_stack: tuple[BaseSegment, ...]
) -> BaseSegment:
    """Return the nearest SELECT around a ``WITH`` expression, or the file root."""
    for parent in reversed(parent_stack):
        if parent.is_type("select_statement"):
            return parent
    if parent_stack:
        return parent_stack[0]
    return context_segment


def referenced_column_names(scope: BaseSegment) -> set[str]:
    """Collect column names referenced in ``scope``, ignoring ``WITH`` variables."""
    variable_ref_ids = _with_expression_variable_ref_ids(scope)
    names: set[str] = set()
    for ref in scope.recursive_crawl("column_reference"):
        if ref.uuid in variable_ref_ids:
            continue
        identifiers = ref.get_children(*_IDENTIFIER_TYPES)
        # ``s.f`` is a field access when ``s`` is a WITH variable; those refs
        # are already excluded above. Remaining qualified refs contribute the
        # column name, e.g. ``t.id`` contributes ``ID``.
        names.add(identifier_name(identifiers[-1]))
    return names


def _with_expression_variable_ref_ids(scope: BaseSegment) -> set[int]:
    """Return ids of column references that name a ``WITH`` expression variable."""
    ref_ids: set[int] = set()
    for with_expression in scope.recursive_crawl("with_expression"):
        assignments, result = parse_with_expression(with_expression)
        declared: set[str] = set()
        for _, name, expression in assignments:
            _collect_variable_refs(expression, declared, ref_ids)
            declared.add(name)
        if result is not None:
            _collect_variable_refs(result, declared, ref_ids)
    return ref_ids


def _collect_variable_refs(
    expression: BaseSegment, declared: set[str], ref_ids: set[int]
) -> None:
    """Record column references in ``expression`` that resolve to ``declared``."""
    if not declared:
        return
    for ref in expression.recursive_crawl(
        "column_reference",
        no_recursive_seg_type=["select_statement"],
    ):
        identifiers = ref.get_children(*_IDENTIFIER_TYPES)
        if identifiers and identifier_name(identifiers[0]) in declared:
            ref_ids.add(ref.uuid)

    # Subqueries inside a WITH expression can still use the variables declared
    # before them, so walk nested selects separately and keep those refs.
    for select in expression.recursive_crawl("select_statement"):
        for ref in select.recursive_crawl(
            "column_reference",
            no_recursive_seg_type=["select_statement"],
        ):
            identifiers = ref.get_children(*_IDENTIFIER_TYPES)
            if identifiers and identifier_name(identifiers[0]) in declared:
                ref_ids.add(ref.uuid)
