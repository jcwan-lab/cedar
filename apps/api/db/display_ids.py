"""Parse a literal Web record number after the caller chooses the entity and scope."""

from sqlalchemy import or_
from sqlalchemy.orm import InstrumentedAttribute
from sqlalchemy.sql.elements import ColumnElement

MAX_DISPLAY_ID = 2**53 - 1


def display_number(value: str) -> int | None:
    digits = value.removeprefix("#")
    if not (1 <= len(digits) <= 16 and digits.isascii() and digits.isdecimal()):
        return None
    number = int(digits)
    if str(number) != digits or not 1 <= number <= MAX_DISPLAY_ID:
        return None
    return number


def number_or_name(
    query: str, column: InstrumentedAttribute[int], name_match: ColumnElement[bool]
) -> ColumnElement[bool]:
    """Reserve #N for exact lookups. Bare digits can also be a name or name fragment."""
    number = display_number(query)
    if number is None:
        return name_match
    by_id = column == number
    return by_id if query.startswith("#") else or_(by_id, name_match)
