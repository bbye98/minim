from __future__ import annotations

import math
import re
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from ._types import COLLECTION_TYPES, BytesLike

if TYPE_CHECKING:
    import types
    from collections.abc import Callable
    from typing import Any

    from ._types import Collection

ASCII_CHARS_REGEX = re.compile("[\x20-\x7e]*$")
REMOVE_SEPARATOR_TABLE = str.maketrans("", "", "‐‒–—―−-")

set_obj_attr = object.__setattr__


def as_buffer(buffer: BytesLike, /) -> memoryview:
    """
    Return a view into a bytes-like object.

    Parameters
    ----------
    buffer : BytesLike; positional-only
        Bytes-like object supporting the buffer protocol.

        **Examples**: :code:`b"data"`, :code:`bytearray(b"data")`,
        :code:`memoryview(b"data")`.

    Returns
    -------
    view : memoryview
        View into the buffer's contents.

    Raises
    ------
    TypeError
        If `buffer` is not a bytes-like object.

    Examples
    --------
    >>> buffer = as_buffer(b"test")
    >>> type(buffer)
    <class 'memoryview'>
    >>> buffer.tobytes()
    b'test'
    """
    validate_type("buffer", buffer, BytesLike)

    if isinstance(buffer, memoryview):
        return buffer

    return memoryview(buffer)


def coerce_number(
    name: str,
    value: float | bytes | str,
    data_type: type,
    /,
    lower_bound: float | None = None,
    upper_bound: float | None = None,
) -> int | float:
    """
    Validate a numeric-like value and coerce it to a number.

    Parameters
    ----------
    name : str; positional-only
        Parameter name for the numeric-like value.

    value : int, float, bytes, or str; positional-only
        Numeric-like value.

        **Examples**: :code:`1.5`, :code:`"42"`, :code:`b"3.14"`.

    data_type : type; positional-only
        Allowed numeric data type.

    lower_bound : int or float; optional
        Lower bound, inclusive.

    upper_bound : int or float; optional
        Upper bound, inclusive.

    Returns
    -------
    value : int or float
        Coerced numeric value.

    Raises
    ------
    TypeError
        If `data_type` is not a type or `value` is neither an instance
        of `data_type` nor the bytes or string representation of one.

    ValueError
        If `value` cannot be converted to `data_type` or is outside the
        specified range.

    Examples
    --------
    >>> coerce_number("count", "42", int)
    42
    >>> coerce_number("rate", "1.5", float, upper_bound=2.0)
    1.5
    """
    validate_type("data_type", data_type, type)

    if isinstance(value, bytes | str):
        try:
            value = data_type(value)
        except (TypeError, OverflowError, ValueError):
            raise ValueError(
                f"`{name}` must be a(n) {data_type.__name__} or the "
                f"string representation of one, not {value!r}."
            ) from None

    validate_number(
        name,
        value,
        data_type,
        lower_bound=lower_bound,
        upper_bound=upper_bound,
    )
    return value


def copy_docstring(
    source: Callable[..., Any], /
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Return a decorator that copies the docstring from one function to
    another.

    Parameters
    ----------
    source : Callable[..., Any]; positional-only
        Function whose docstring is to be copied.

        **Examples**: :code:`len`, :code:`str.join`.

    Returns
    -------
    decorator : Callable[[Callable[..., Any]], Callable[..., Any]]
        Decorator that replaces the docstring of the decorated function
        with that of `source`.

    Examples
    --------
    >>> @copy_docstring(len)
    ... def length(obj):
    ...     return len(obj)
    >>> length.__doc__ == len.__doc__
    True
    """

    def decorator(destination: Callable[..., Any]) -> Callable[..., Any]:
        destination.__doc__ = source.__doc__
        return destination

    return decorator


def join_values(
    values: Any,
    /,
    *,
    fmt: Callable[[Any], str] = repr,
    sort: bool = True,
    whitespace: bool = True,
) -> str:
    """
    Concatenate values into a formatted, comma-delimited string.

    Parameters
    ----------
    values : Any; positional-only
        Values.

        **Examples**: :code:`[1, 2]`, :code:`"abc"`, :code:`{1, 2}`.

    fmt : Callable[[Any], str]; keyword-only; default: :code:`repr`
        Function to format each value into a string.

    sort : bool; keyword-only; default: :code:`True`
        Whether to sort the formatted values lexicographically.

    whitespace : bool; keyword-only; default: :code:`True`
        Whether to include whitespace after commas.

    Returns
    -------
    joined_values : str
        Comma-delimited string of the formatted values, sorted
        lexicographically if `sort` is :code:`True`.

    Raises
    ------
    TypeError
        If `fmt` does not return a string for every value or the
        formatted values cannot be sorted.

    Examples
    --------
    >>> join_values(["b", "a"])
    "'a', 'b'"
    >>> join_values([2, 10, 1], fmt=str, whitespace=False)
    '1,10,2'
    """
    if not isinstance(values, COLLECTION_TYPES):
        values = [values]
    values = map(fmt, values)
    if sort:
        values = sorted(values)
    return f",{' ' if whitespace else ''}".join(values)


def normalize_barcode(barcode: int | str, /) -> str:
    """
    Validate and normalize a Universal Product Code (UPC) or European
    Article Number (EAN) barcode.

    Parameters
    ----------
    barcode : int or str; positional-only
        UPC or EAN barcode.

        **Examples**: :code:`"0051000000118"`, :code:`123456789012`.

    Returns
    -------
    barcode : str
        Normalized UPC or EAN barcode without whitespace or separators.

    Raises
    ------
    TypeError
        If `barcode` is neither an integer nor a string.

    ValueError
        If `barcode` is an invalid UPC or EAN barcode.

    Examples
    --------
    >>> normalize_barcode("0-051000-00011-8")
    '0051000000118'
    """
    barcode = (
        str(barcode)
        if isinstance(barcode, int)
        else normalize_string(
            "barcode", barcode, remove_all_whitespace=True
        ).translate(REMOVE_SEPARATOR_TABLE)
    )
    if len(barcode) in (12, 13) and barcode.isascii() and barcode.isdecimal():
        return barcode

    raise ValueError(f"{barcode!r} is not a valid UPC or EAN barcode.")


def normalize_datetime(dt: str | datetime, fmt: str, /) -> str:
    """
    Validate, normalize, and stringify a datetime.

    Parameters
    ----------
    dt : str or datetime; positional-only
        Datetime or its string representation.

        **Examples**: :code:`"2000-01-02"`, \
        :code:`datetime(2000, 1, 2)`.

    fmt : str; positional-only
        Format string used to parse and/or format the datetime.

        **Examples**: :code:`"%Y-%m-%d"`, :code:`"%m/%d/%Y"`.

    Returns
    -------
    dt : str
        Normalized datetime string.

    Raises
    ------
    TypeError
        If `dt` is neither a string nor a :class:`~datetime.datetime`
        object or `fmt` is not a string.

    ValueError
        If `dt` is a string that does not match `fmt` or represents an
        invalid datetime.

    Examples
    --------
    >>> normalize_datetime("2000-1-2", "%Y-%m-%d")
    '2000-01-02'
    """
    validate_type("dt", dt, str | datetime)
    validate_type("fmt", fmt, str)

    if isinstance(dt, str):
        return datetime.strptime(dt.strip(), fmt).strftime(fmt)

    return dt.strftime(fmt)


def normalize_isrc(isrc: str, /) -> str:
    """
    Validate and normalize an International Standard Recording Code
    (ISRC).

    Parameters
    ----------
    isrc : str; positional-only
        ISRC.

        **Example**: :code:`"US-ABC-12-34567"`.

    Returns
    -------
    isrc : str
        Normalized ISRC without whitespace or separators.

    Raises
    ------
    TypeError
        If `isrc` is not a string.

    ValueError
        If `isrc` is an invalid ISRC.

    Examples
    --------
    >>> normalize_isrc("us-abc-12-34567")
    'USABC1234567'
    """
    isrc = (
        normalize_string("isrc", isrc, remove_all_whitespace=True)
        .translate(REMOVE_SEPARATOR_TABLE)
        .upper()
    )
    if (
        len(isrc) == 12
        and isrc.isascii()
        and isrc[:2].isalpha()
        and isrc[2:5].isalnum()
        and isrc[5:].isdigit()
    ):
        return isrc

    raise ValueError(f"{isrc!r} is not a valid ISRC.")


def normalize_iswc(iswc: str, /) -> str:
    """
    Validate and normalize an International Standard Musical Work Code
    (ISWC).

    Parameters
    ----------
    iswc : str; positional-only
        ISWC.

        **Example**: :code:`"T-123456789-0"`.

    Returns
    -------
    iswc : str
        Normalized ISWC without whitespace or separators.

    Raises
    ------
    TypeError
        If `iswc` is not a string.

    ValueError
        If `iswc` is an invalid ISWC.

    Examples
    --------
    >>> normalize_iswc("t-123456789-0")
    'T1234567890'
    """
    iswc = (
        normalize_string("iswc", iswc, remove_all_whitespace=True)
        .translate(REMOVE_SEPARATOR_TABLE)
        .upper()
    )
    if (
        len(iswc) == 11
        and iswc.isascii()
        and iswc[0] == "T"
        and iswc[1:].isdigit()
        and (
            1
            + sum(
                (index + 1) * int(digit)
                for index, digit in enumerate(iswc[1:-1])
            )
        )
        % 10
        != int(iswc[-1])
    ):
        return iswc

    raise ValueError(f"{iswc!r} is not a valid ISWC.")


def normalize_string(
    name: str,
    string: str,
    /,
    *,
    allow_empty: bool = False,
    remove_all_whitespace: bool = False,
) -> str:
    """
    Validate and normalize a string.

    Parameters
    ----------
    name : str; positional-only
        Parameter name for the string.

    string : str; positional-only
        String.

        **Examples**: :code:`"  hello  "`, :code:`"a b c"`.

    allow_empty : bool; keyword-only; default: :code:`False`
        Whether to allow empty strings.

    remove_all_whitespace : bool; keyword-only; default: :code:`False`
        Whether to remove all whitespace throughout the string. If
        :code:`False`, only leading and trailing whitespace is removed.

    Returns
    -------
    string : str
        Normalized string with leading and trailing (or all with
        :code:`remove_all_whitespace=True`) whitespace removed.

    Raises
    ------
    TypeError
        If `string` is not a string.

    ValueError
        If `string` is an empty string and :code:`allow_empty=False`.

    Examples
    --------
    >>> normalize_string("title", "  Dune  ")
    'Dune'
    >>> normalize_string("tag", " a b c ", remove_all_whitespace=True)
    'abc'
    """
    validate_type(name, string, str)
    string = (
        "".join(string.split()) if remove_all_whitespace else string.strip()
    )
    if allow_empty or string:
        return string

    raise ValueError(f"`{name}` cannot be an empty string.")


def validate_country_code(country_code: str, /) -> None:
    """
    Validate the format of an International Organization for
    Standardization (ISO) 3166-1 alpha-2 country code.

    Parameters
    ----------
    country_code : str; positional-only
        ISO 3166-1 alpha-2 country code.

    Raises
    ------
    TypeError
        If `country_code` is not a string.

    ValueError
        If `country_code` is not a valid ISO 3166-1 alpha-2 country
        code.

    Examples
    --------
    >>> validate_country_code("US")
    """
    validate_type("country_code", country_code, str)
    if (
        len(country_code) != 2
        or not country_code.isascii()
        or not country_code.isalpha()
    ):
        raise ValueError(
            f"{country_code!r} is not a valid ISO 3166-1 alpha-2 country code."
        )


def validate_iso_8859_1_string(name: str, value: bytes | str, /) -> None:
    """
    Validate that a string contains only ISO-8859-1 characters.

    Parameters
    ----------
    name : str; positional-only
        Parameter name for the ISO-8859-1 string.

    value : bytes or str; positional-only
        ISO-8859-1 string.

        **Examples**: :code:`"café"`, :code:`b"Groot"`.

    Raises
    ------
    TypeError
        If `value` is not bytes or a string.

    ValueError
        If `value` does not contain only ISO-8859-1 characters.

    Examples
    --------
    >>> validate_iso_8859_1_string("place", "café")
    """
    validate_type(name, value, bytes | str)
    if isinstance(value, str):
        try:
            value.encode("iso-8859-1")
        except UnicodeEncodeError:
            raise ValueError(
                f"`{name}` must contain only ISO-8859-1 characters."
            ) from None


def validate_language_code(language_code: str, /, *, length: int = 2) -> None:
    """
    Validate the format of an International Organization for
    Standardization (ISO) 639 language code.

    Parameters
    ----------
    language_code : str; positional-only
        ISO 639 language code.

    length : int; keyword-only; default: :code:`2`
        Expected length of the language code.

        **Valid values**: :code:`2`, :code:`3`.

    Raises
    ------
    TypeError
        If `language_code` is not a string or `length` is not an
        integer.

    ValueError
        If `language_code` is not a valid ISO 639 language code or
        `length` is outside the range 2–3, inclusive.

    Examples
    --------
    >>> validate_language_code("en")
    >>> validate_language_code("eng", length=3)
    """
    validate_type("language_code", language_code, str)
    validate_number("length", length, int, lower_bound=2, upper_bound=3)
    if (
        len(language_code) != length
        or not language_code.isascii()
        or not language_code.isalpha()
    ):
        raise ValueError(
            f"{language_code!r} is not a valid ISO 639 language code."
        )


def validate_locale(locale: str, /) -> None:
    """
    Validate that a locale identifier consists of an ISO 639-1 language
    code and an ISO 3166-1 alpha-2 country code joined by an underscore.

    Parameters
    ----------
    locale : str; positional-only
        Locale identifier consisting of ISO 639-1 language code and \
        ISO 3166-1 alpha-2 country code joined by underscore.

    Raises
    ------
    TypeError
        If `locale` is not a string.

    ValueError
        If `locale` is not a valid locale identifier.

    Examples
    --------
    >>> validate_locale("en_US")
    """
    validate_type("locale", locale, str)
    if (
        len(locale) != 5
        or not locale.isascii()
        or locale[2] != "_"
        or not locale[:2].isalpha()
        or not locale[3:].isalpha()
    ):
        raise ValueError(
            f"{locale!r} is not a valid locale identifier consisting "
            "of an ISO 639-1 language code and an ISO 3166-1 alpha-2 "
            "country code joined by an underscore."
        )


def validate_musical_key(key: str, /) -> None:
    """
    Validate the format of a musical key.

    Parameters
    ----------
    key : str; positional-only
        Musical key.

        **Examples**: :code:`"C"`, :code:`"Cm"`, :code:`"F#"`,
        :code:`"o"` for off-key.

    Raises
    ------
    TypeError
        If `key` is not a string.

    ValueError
        If `key` is not a valid musical key.

    Examples
    --------
    >>> validate_musical_key("Cm")
    """
    validate_type("key", key, str)
    if key != "o" and not re.fullmatch(r"[A-G][b#]?m?", key):
        raise ValueError(f"{key!r} is not a valid musical key.")


def validate_number(
    name: str,
    number: float,
    data_type: type | types.UnionType,
    /,
    lower_bound: float | None = None,
    upper_bound: float | None = None,
) -> None:
    """
    Validate the data type and value of a number.

    Parameters
    ----------
    name : str; positional-only
        Parameter name for the number.

    number : int or float; positional-only
        Number.

    data_type : type or UnionType; positional-only
        Allowed numeric data types.

    lower_bound : int or float; optional
        Lower bound, inclusive.

    upper_bound : int or float; optional
        Upper bound, inclusive.

    Raises
    ------
    TypeError
        If `number` is not an instance of `data_type`.

    ValueError
        If `number` is NaN or outside the specified range.

    Examples
    --------
    >>> validate_number("count", 42, int, upper_bound=100)
    """
    validate_type(name, number, data_type)
    validate_range(
        name, number, lower_bound=lower_bound, upper_bound=upper_bound
    )


def validate_range(
    name: str,
    number: float,
    /,
    lower_bound: float | None = None,
    upper_bound: float | None = None,
) -> None:
    """
    Validate that a number is within the specified bounds.

    Parameters
    ----------
    name : str; positional-only
        Parameter name for the number.

    number : int or float; positional-only
        Number.

    lower_bound : int or float; optional
        Lower bound, inclusive.

    upper_bound : int or float; optional
        Upper bound, inclusive.

    Raises
    ------
    ValueError
        If `number` is NaN oroutside the specified range.

    Examples
    --------
    >>> validate_range("count", 42, lower_bound=0, upper_bound=100)
    """
    if isinstance(number, float) and math.isnan(number):
        raise ValueError(f"`{name}` cannot be NaN.")

    has_lower_bound = lower_bound is not None
    has_upper_bound = upper_bound is not None
    if (
        has_lower_bound
        and number < lower_bound
        or has_upper_bound
        and number > upper_bound
    ):
        if has_lower_bound:
            if has_upper_bound:
                emsg = f"between {lower_bound} and {upper_bound}, inclusive"
            else:
                emsg = f"greater than or equal to {lower_bound}"
        else:
            emsg = f"less than or equal to {upper_bound}"
        raise ValueError(f"`{name}` must be {emsg}.")


def validate_type(
    name: str, value: Any, data_type: type | types.UnionType, /
) -> None:
    """
    Validate the data type of a variable.

    Parameters
    ----------
    name : str; positional-only
        Parameter name for the variable.

    value : Any; positional-only
        Variable value.

    data_type : type or UnionType; positional-only
        Allowed data types.

    Raises
    ------
    TypeError
        If `value` is not an instance of `data_type`.

    Examples
    --------
    >>> validate_type("count", 42, int)
    """
    if not isinstance(value, data_type):
        data_type_str = (
            data_type.__name__
            if isinstance(data_type, type)
            else str(data_type)
        )
        raise TypeError(
            f"`{name}` must be a(n) {data_type_str}, not a(n) "
            f"{type(value).__name__}."
        )


def validate_uuids(uuids: str | Collection[str], /) -> None:
    """
    Validate universally unique identifiers (UUIDs).

    Parameters
    ----------
    uuids : str or Collection[str]; positional-only
        UUIDs.

        **Examples**: :code:`"f81d4fae-7dec-11d0-a765-00a0c91e6bf6"`,
        :code:`["f81d4fae-7dec-11d0-a765-00a0c91e6bf6"]`.

    Raises
    ------
    TypeError
        If `uuids` is neither a string nor a collection of strings.

    ValueError
        If `uuids` contains an invalid UUID.

    Examples
    --------
    >>> validate_uuids("f81d4fae-7dec-11d0-a765-00a0c91e6bf6")
    """
    if isinstance(uuids, str):
        try:
            uuid.UUID(uuids)
        except ValueError as exc:
            raise ValueError(f"{uuids!r} is not a valid UUID.") from exc

    elif isinstance(uuids, COLLECTION_TYPES):
        for uuid_ in uuids:
            validate_uuids(uuid_)
    else:
        raise TypeError(
            "`uuids` must be one or more strings, not a(n) "
            f"{type(uuids).__name__}."
        )
