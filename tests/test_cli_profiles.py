from eka.config import (CONFIGS, NASA_IMPROVED, NASA_INDEX_DIR,
                        nasa_lifecycle_profile)
from scripts.ask import resolve_runtime


def test_nasa_lifecycle_profile_matches_index_variant():
    assert nasa_lifecycle_profile("heading") == "nasa"
    assert nasa_lifecycle_profile("fixed") == "nasa-fixed"


def test_ask_cli_can_select_nasa_without_changing_meridian_default():
    meridian, meridian_root = resolve_runtime("meridian", "improved")
    nasa, nasa_root = resolve_runtime("nasa", "improved")
    assert meridian is CONFIGS["improved"]
    assert meridian_root is None
    assert nasa is NASA_IMPROVED
    assert nasa_root == NASA_INDEX_DIR
