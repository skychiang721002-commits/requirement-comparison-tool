from app.services.text_normalizer import (
    find_matched_terms,
    normalize_for_indexing,
    tokenize_for_bm25,
)


def test_normalize_repairs_doors_artifacts() -> None:
    raw = "REQUIREMEN\nT\tfor display\xa0operating at –40°C to +85°C\r\n\r\n\r\nEnd"
    cleaned = normalize_for_indexing(raw)
    assert "REQUIREMENT" in cleaned
    assert "\t" not in cleaned
    assert "-40°C" in cleaned


def test_tokenize_preserves_engineering_codes_and_french_accents() -> None:
    text = (
        "SMT8.2 test validates 2560x1440 screen under UTE-80-811 and B14 6860 "
        "with SW/HW reliability at -40°C and 9,5V."
    )
    tokens = tokenize_for_bm25(text)
    assert "smt8.2" in tokens
    assert "2560x1440" in tokens
    assert "ute-80-811" in tokens
    assert "b14" in tokens
    assert "6860" in tokens
    assert "sw" in tokens
    assert "hw" in tokens
    assert "-40°c" in tokens


def test_find_matched_terms_handles_accents_and_case() -> None:
    q = "Fiabilite electronique UTE-80-811"
    doc = "La fiabilité prévisionnelle électronique selon UTE-80-811."
    matched = find_matched_terms(q, doc)
    assert "ute-80-811" in matched
    assert "fiabilite" in matched
    assert "electronique" in matched


def test_tokenize_splits_sticky_underscore_tokens() -> None:
    text = (
        'The PANEL_UNIT_17"_Xcan mount glass. '
        'The PANEL_UNIT_17"_XPCBA sits behind the TFT panel.'
    )
    tokens = tokenize_for_bm25(text)
    assert "mount" in tokens
    assert "glass" in tokens
    assert "pcba" in tokens
    assert "tft" in tokens
    assert "panel" in tokens
