from app.ingestion.extraction import extract_gtin_identifiers, extract_model_identifiers, split_structured_models
from app.ingestion.normalize import (
    clean_text,
    gtin_check_digit_valid,
    gtin_key,
    mask_serial,
    model_key,
    normalize_brand,
    normalize_serial,
)


def test_strict_model_key_preserves_punctuation_and_uppercases():
    key = model_key("  dpw-3100 den ")
    assert key is not None
    assert key.strict == "DPW-3100 DEN"
    assert key.relaxed == "DPW3100DEN"


def test_relaxed_model_key_removes_only_separators():
    assert model_key("A-1263").relaxed == model_key("a1263").relaxed
    assert model_key("A-1263").strict != model_key("A1263").strict


def test_model_key_applies_unicode_nfkc():
    key = model_key("ＡＢ－１２３")
    assert key is not None
    assert key.strict == "AB-123"


def test_upc_keeps_leading_zero_and_validates_check_digit():
    key = gtin_key("036000291452")
    assert key.valid
    assert key.digits == "036000291452"
    assert key.gtin14 == "00036000291452"


def test_upc_with_wrong_check_digit_is_invalid_and_has_no_gtin14():
    key = gtin_key("036000291453")
    assert not key.valid
    assert key.gtin14 is None
    assert key.digits == "036000291453"


def test_eleven_digit_code_is_not_a_valid_gtin():
    assert not gtin_key("19107481113").valid


def test_ean13_and_gtin8_check_digits():
    assert gtin_check_digit_valid("4006381333931")
    assert gtin_check_digit_valid("96385074")
    assert not gtin_check_digit_valid("96385075")


def test_upc_separators_are_ignored_for_digits():
    assert gtin_key("0 36000 29145 2").digits == "036000291452"


def test_serial_preserves_case_and_leading_zeros():
    assert normalize_serial("  0042abC ") == "0042abC"


def test_mask_serial_reveals_only_last_four():
    assert mask_serial("SN12345678") == "••••••5678"
    assert mask_serial("123") == "•••"
    assert mask_serial(None) is None


def test_brand_normalization_uses_aliases_without_fuzzy_matching():
    aliases = {"bca": "backcountry access"}
    assert normalize_brand("BCA", aliases) == "backcountry access"
    assert normalize_brand("B.C.A.", aliases) == "b c a"


def test_clean_text_collapses_whitespace_and_nbsp():
    assert clean_text("a  b\n\tc") == "a b c"


def test_extracts_model_lists_with_conjunctions():
    found = {
        i.raw_value for i in extract_model_identifiers("Recalled model numbers 2040-02840, 2040-02850 and 2040-02870.")
    }
    assert found == {"2040-02840", "2040-02850", "2040-02870"}


def test_extracts_quoted_model_number():
    found = [i.normalized_value for i in extract_model_identifiers('The model number is "LY0204A". The nine-digit')]
    assert found == ["LY0204A"]


def test_extraction_ignores_years_and_tokens_without_digits():
    found = {i.raw_value for i in extract_model_identifiers("model year 2021 and model Deluxe were sold")}
    assert found == set()


def test_extracted_identifiers_carry_evidence_window():
    found = extract_model_identifiers("This recall involves Anker PowerCore 10000 power banks with model number A1263.")
    assert found[0].normalized_value == "A1263"
    assert "model number A1263" in found[0].evidence_text


def test_extracts_upc_codes_and_flags_validity():
    found = {i.raw_value: i.gtin14 for i in extract_gtin_identifiers("UPC 840147407689 and UPC 19107481113")}
    assert found["840147407689"] == "00840147407689"
    assert found["19107481113"] is None


def test_structured_model_field_split():
    assert split_structured_models("A1, A2; A3 and A4") == ["A1", "A2", "A3", "A4"]
