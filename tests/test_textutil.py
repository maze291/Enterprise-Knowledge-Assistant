from eka.textutil import (fact_present, is_table_separator, normalize_for_match,
                          split_units, stem_lite, tokenize)


def test_tokenize_keeps_codes_whole_and_in_parts():
    toks = tokenize("Error ATLC-4012 occurred")
    assert "atlc-4012" in toks
    assert "atlc" in toks and "4012" in toks


def test_stem_lite():
    assert stem_lite("supports") == "support"
    assert stem_lite("approved") == "approv"
    assert stem_lite("gas") == "gas"  # too short to strip


def test_fact_present_normalizes_currency_and_commas():
    assert fact_present("2500", "Trips above $2,500 need approval")
    assert fact_present("$350", "a stipend of $350 per calendar year")
    assert fact_present("50 gb", "The maximum file size is 50GB.")
    assert not fact_present("200", "costs $1,200 per year")  # inside 1200
    assert not fact_present("500", "about $2,500 in total")  # inside 2500


def test_normalize_for_match_digit_letter_split():
    assert normalize_for_match("50GB") == "50 gb"


def test_split_units_sentences_bullets_rows():
    text = "First sentence. Second sentence!\n- bullet one\n| a | b |\n| --- | --- |\n| 1 | 2 |"
    units = split_units(text)
    assert "First sentence." in units
    assert "- bullet one" in units
    assert "| 1 | 2 |" in units
    assert any(is_table_separator(u) for u in units)
