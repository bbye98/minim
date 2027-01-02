import mmap
from datetime import datetime

import pytest

from minim._utility import (
    as_buffer,
    coerce_number,
    copy_docstring,
    join_values,
    normalize_barcode,
    normalize_datetime,
    normalize_isrc,
    normalize_iswc,
    normalize_string,
    validate_country_code,
    validate_iso_8859_1_string,
    validate_language_code,
    validate_locale,
    validate_musical_key,
    validate_number,
    validate_range,
    validate_type,
    validate_uuids,
)


def test_as_buffer_bytes():
    view = as_buffer(b"test")
    assert isinstance(view, memoryview)
    assert view.tobytes() == b"test"


def test_as_buffer_bytearray():
    view = as_buffer(bytearray(b"test"))
    assert isinstance(view, memoryview)
    assert view.tobytes() == b"test"


def test_as_buffer_memoryview_passthrough():
    original = memoryview(b"test")
    assert as_buffer(original) is original


def test_as_buffer_mmap(tmp_path):
    file_path = tmp_path / "data.bin"
    file_path.write_bytes(b"test")
    with file_path.open("r+b") as file:
        mm = mmap.mmap(file.fileno(), 0)
        view = as_buffer(mm)
        assert isinstance(view, memoryview)
        assert view.tobytes() == b"test"
        del view
        mm.close()


def test_as_buffer_invalid_type():
    with pytest.raises(TypeError, match="`buffer` must be"):
        as_buffer("not bytes-like")


def test_coerce_number_from_string():
    assert coerce_number("x", "42", int) == 42
    assert coerce_number("x", "1.618", float) == 1.618
    assert coerce_number("x", b"3.14", float) == 3.14


def test_coerce_number_already_number():
    assert coerce_number("x", 1.618, float) == 1.618


def test_coerce_number_union_type():
    with pytest.raises(TypeError, match=r"`data_type` must be a\(n\) type"):
        coerce_number("x", 1, int | float)


def test_coerce_number_both_bounds():
    assert coerce_number("x", 1, int, lower_bound=1, upper_bound=3) == 1
    assert coerce_number("x", 3, int, lower_bound=1, upper_bound=3) == 3
    with pytest.raises(ValueError, match="between 1 and 3"):
        coerce_number("x", 0, int, lower_bound=1, upper_bound=3)
    with pytest.raises(ValueError, match="between 1 and 3"):
        coerce_number("x", 4, int, lower_bound=1, upper_bound=3)


def test_coerce_number_nan():
    with pytest.raises(ValueError, match="cannot be NaN"):
        coerce_number("x", float("nan"), float)


def test_coerce_number_invalid_string():
    with pytest.raises(ValueError, match="or the string representation"):
        coerce_number("x", "not a number", float)


def test_coerce_number_non_numeric_type():
    with pytest.raises(TypeError, match="`x` must be"):
        coerce_number("x", object(), float)


def test_copy_docstring():
    def source():
        """docstring"""

    @copy_docstring(source)
    def destination():
        pass

    assert destination.__doc__ == "docstring"


def test_join_values_non_collection():
    assert join_values("b") == "'b'"


def test_join_values_collection_default():
    assert join_values(["b", "a", "c"]) == "'a', 'b', 'c'"


def test_join_values_no_whitespace_custom_fmt():
    assert join_values((2, 10, 1), fmt=str, whitespace=False) == "1,10,2"


def test_join_values_fmt_non_string():
    with pytest.raises(TypeError):
        join_values((1, 2), fmt=lambda x: x)


def test_join_values_set():
    assert join_values({"x", "y"}, fmt=str) == "x, y"


def test_normalize_barcode_int():
    assert normalize_barcode(123456789012) == "123456789012"


def test_normalize_barcode_valid_ean():
    assert normalize_barcode("0051000000118") == "0051000000118"


def test_normalize_barcode_strips_whitespace_and_separators():
    assert normalize_barcode("  0-051000-00011-8  ") == "0051000000118"
    # Unicode dashes are also removed
    assert normalize_barcode("0‐051000‒00011–8") == "0051000000118"


def test_normalize_barcode_invalid_length():
    with pytest.raises(ValueError, match="is not a valid UPC or EAN"):
        normalize_barcode("123")


def test_normalize_barcode_non_decimal():
    with pytest.raises(ValueError, match="is not a valid UPC or EAN"):
        normalize_barcode("005100000011A")


def test_normalize_barcode_non_ascii():
    with pytest.raises(ValueError, match="is not a valid UPC or EAN"):
        normalize_barcode("００５１００００００１１８")


def test_normalize_barcode_wrong_type():
    with pytest.raises(TypeError, match="`barcode` must be"):
        normalize_barcode(1.5)


def test_normalize_datetime_from_string():
    assert normalize_datetime("01/23/1945", "%m/%d/%Y") == "01/23/1945"
    assert normalize_datetime(" 2022-2-2 ", "%Y-%m-%d") == "2022-02-02"


def test_normalize_datetime_from_datetime():
    dt = datetime(2000, 1, 2, 3, 4, 5)
    assert normalize_datetime(dt, "%Y-%m-%d %H:%M:%S") == "2000-01-02 03:04:05"


def test_normalize_datetime_invalid_string():
    with pytest.raises(ValueError):
        normalize_datetime("not a date", "%Y-%m-%d")


def test_normalize_datetime_wrong_dt_type():
    with pytest.raises(TypeError, match="`dt` must be"):
        normalize_datetime(12345, "%Y-%m-%d")


def test_normalize_datetime_wrong_fmt_type():
    with pytest.raises(TypeError, match="`fmt` must be"):
        normalize_datetime("2000-01-02", 123)


def test_normalize_isrc_valid():
    assert normalize_isrc("USABC1234567") == "USABC1234567"
    assert normalize_isrc("us abc 12 34567") == "USABC1234567"
    assert normalize_isrc("US-ABC-12-34567") == "USABC1234567"


def test_normalize_isrc_invalid():
    with pytest.raises(ValueError, match="is not a valid ISRC"):
        normalize_isrc("USABC123456")
    with pytest.raises(ValueError, match="is not a valid ISRC"):
        normalize_isrc("123ABC1234567")
    with pytest.raises(ValueError, match="is not a valid ISRC"):
        normalize_isrc("USABC123456A")


def test_normalize_isrc_wrong_type():
    with pytest.raises(TypeError, match="`isrc` must be"):
        normalize_isrc(123456789012)


def test_normalize_iswc_valid():
    # Check digit 0 is valid since (1 + 285) % 10 = 6 != 0
    assert normalize_iswc("T1234567890") == "T1234567890"
    assert normalize_iswc("t 123456789 0") == "T1234567890"
    assert normalize_iswc("T-123456789-0") == "T1234567890"


def test_normalize_iswc_invalid():
    with pytest.raises(ValueError, match="is not a valid ISWC"):
        normalize_iswc("X1234567890")
    with pytest.raises(ValueError, match="is not a valid ISWC"):
        normalize_iswc("T1234567896")  # checksum matches -> invalid
    with pytest.raises(ValueError, match="is not a valid ISWC"):
        normalize_iswc("T123456789")  # too short


def test_normalize_iswc_wrong_type():
    with pytest.raises(TypeError, match="`iswc` must be"):
        normalize_iswc(12345678901)


def test_normalize_string_strip():
    assert normalize_string("name", "  Groot  ") == "Groot"


def test_normalize_string_remove_all_whitespace():
    assert (
        normalize_string(
            "name", "  I \t am \n Groot", remove_all_whitespace=True
        )
        == "IamGroot"
    )


def test_normalize_string_empty_allowed():
    assert normalize_string("string", "   ", allow_empty=True) == ""


def test_normalize_string_empty_not_allowed():
    with pytest.raises(ValueError, match="cannot be an empty string"):
        normalize_string("string", "   ")


def test_normalize_string_wrong_type():
    with pytest.raises(TypeError, match="`string` must be"):
        normalize_string("string", 123)


def test_validate_country_code_valid():
    validate_country_code("US")
    validate_country_code("gb")


def test_validate_country_code_wrong_length():
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        validate_country_code("USA")
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        validate_country_code("U")


def test_validate_country_code_non_alpha():
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        validate_country_code("U1")


def test_validate_country_code_non_ascii():
    with pytest.raises(ValueError, match="ISO 3166-1 alpha-2"):
        validate_country_code("ÜS")


def test_validate_country_code_wrong_type():
    with pytest.raises(TypeError, match="`country_code` must be"):
        validate_country_code(1)


def test_validate_iso_8859_1_string_str():
    validate_iso_8859_1_string("place", "café")


def test_validate_iso_8859_1_string_str_non_latin1():
    with pytest.raises(ValueError, match="ISO-8859-1"):
        validate_iso_8859_1_string("char", chr(0x4E2D))


def test_validate_iso_8859_1_string_bytes():
    validate_iso_8859_1_string("name", b"Groot")


def test_validate_iso_8859_1_string_wrong_type():
    with pytest.raises(TypeError, match="`string` must be"):
        validate_iso_8859_1_string("string", 123)


def test_validate_language_code_default_length():
    validate_language_code("en")


def test_validate_language_code_length_3():
    validate_language_code("eng", length=3)


def test_validate_language_code_wrong_length_value():
    with pytest.raises(ValueError, match="between 2 and 3"):
        validate_language_code("en", length=4)


def test_validate_language_code_invalid_code():
    with pytest.raises(ValueError, match="ISO 639"):
        validate_language_code("e")
    with pytest.raises(ValueError, match="ISO 639"):
        validate_language_code("en1")
    with pytest.raises(ValueError, match="ISO 639"):
        validate_language_code("én")


def test_validate_language_code_wrong_type():
    with pytest.raises(TypeError, match="`language_code` must be"):
        validate_language_code(1)


def test_validate_locale_valid():
    validate_locale("en_US")


def test_validate_locale_invalid():
    with pytest.raises(ValueError, match="locale identifier"):
        validate_locale("enUS")
    with pytest.raises(ValueError, match="locale identifier"):
        validate_locale("en_USA")
    with pytest.raises(ValueError, match="locale identifier"):
        validate_locale("en1US")
    with pytest.raises(ValueError, match="locale identifier"):
        validate_locale("e_US")
    with pytest.raises(ValueError, match="locale identifier"):
        validate_locale("én_US")


def test_validate_locale_wrong_type():
    with pytest.raises(TypeError, match="`locale` must be"):
        validate_locale(1)


def test_validate_musical_key_valid():
    for key in (
        "o",
        "C",
        "Cm",
        "Cb",
        "C#",
        "Db",
        "Cbm",
        "C#m",
        "F",
        "F#",
        "Bb",
        "G#m",
        "Am",
        "Bbm",
    ):
        validate_musical_key(key)


def test_validate_musical_key_invalid():
    for key in ("", "H", "H#", "Cx", "C#x", "Cmm", "Cmb", "CB", "c", "1"):
        with pytest.raises(ValueError, match="musical key"):
            validate_musical_key(key)


def test_validate_musical_key_wrong_type():
    with pytest.raises(TypeError, match="`key` must be"):
        validate_musical_key(1)


def test_validate_number_no_bounds():
    validate_number("x", 42, int)
    validate_number("x", 3.14, float)
    validate_number("x", 2, int | float)


def test_validate_number_both_bounds():
    validate_number("x", 1, int, lower_bound=1, upper_bound=3)
    validate_number("x", 3, int, lower_bound=1, upper_bound=3)
    with pytest.raises(ValueError, match="between 1 and 3"):
        validate_number("x", 0, int, lower_bound=1, upper_bound=3)
    with pytest.raises(ValueError, match="between 1 and 3"):
        validate_number("x", 4, int, lower_bound=1, upper_bound=3)


def test_validate_number_wrong_type():
    with pytest.raises(TypeError, match="`x` must be"):
        validate_number("x", "42", int)


def test_validate_number_nan():
    with pytest.raises(ValueError, match="cannot be NaN"):
        validate_number("x", float("nan"), float)


def test_validate_range_no_bounds():
    validate_range("x", 42)


def test_validate_range_lower_bound_only():
    validate_range("x", 2, lower_bound=1)
    with pytest.raises(ValueError, match="greater than or equal to 1"):
        validate_range("x", 0, lower_bound=1)


def test_validate_range_upper_bound_only():
    validate_range("x", 2, upper_bound=3)
    with pytest.raises(ValueError, match="less than or equal to 3"):
        validate_range("x", 4, upper_bound=3)


def test_validate_range_both_bounds():
    validate_range("x", 1, lower_bound=1, upper_bound=3)
    validate_range("x", 3, lower_bound=1, upper_bound=3)
    with pytest.raises(ValueError, match="between 1 and 3"):
        validate_range("x", 0, lower_bound=1, upper_bound=3)
    with pytest.raises(ValueError, match="between 1 and 3"):
        validate_range("x", 4, lower_bound=1, upper_bound=3)


def test_validate_range_nan():
    with pytest.raises(ValueError, match="cannot be NaN"):
        validate_range("x", float("nan"))


def test_validate_type_valid():
    validate_type("x", "test", str)
    validate_type("x", 5, int | float)


def test_validate_type_invalid_type():
    with pytest.raises(
        TypeError, match=r"`x` must be a\(n\) str, not a\(n\) int"
    ):
        validate_type("x", 5, str)


def test_validate_type_invalid_union():
    with pytest.raises(TypeError, match=r"int \| float"):
        validate_type("x", "test", int | float)


def test_validate_uuids_valid_string():
    validate_uuids("f81d4fae-7dec-11d0-a765-00a0c91e6bf6")


def test_validate_uuids_valid_collection():
    validate_uuids(
        [
            "f81d4fae-7dec-11d0-a765-00a0c91e6bf6",
            ("f81d4fae-7dec-11d0-a765-00a0c91e6bf6",),
            {"f81d4fae-7dec-11d0-a765-00a0c91e6bf6"},
        ]
    )


def test_validate_uuids_invalid_string():
    with pytest.raises(ValueError, match="is not a valid UUID"):
        validate_uuids("not-a-uuid")


def test_validate_uuids_invalid_nested():
    with pytest.raises(ValueError, match="is not a valid UUID"):
        validate_uuids(["f81d4fae-7dec-11d0-a765-00a0c91e6bf6", "bad"])


def test_validate_uuids_wrong_type():
    with pytest.raises(TypeError, match="`uuids` must be"):
        validate_uuids(12345)
