"""backend/.env.example documents every setting, and its values are valid."""

import re
from pathlib import Path

from app.config import Settings

EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


def _listed_names() -> set[str]:
    # A commented-out line, such as "# LLM_PRICES_USD_PER_MILLION_TOKENS=...", still documents the setting
    pattern = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=", re.MULTILINE)
    return set(pattern.findall(EXAMPLE.read_text()))


def test_every_setting_is_in_the_env_example():
    missing = sorted(name.upper() for name in Settings.model_fields if name.upper() not in _listed_names())

    assert missing == []


def test_the_env_example_lists_no_unknown_settings():
    unknown = sorted(_listed_names() - {name.upper() for name in Settings.model_fields})

    assert unknown == []


def test_the_env_example_values_are_valid_settings():
    Settings(_env_file=EXAMPLE)
