"""Map UK SIC 2007 codes to their top-level industry section.

A SIC code's first two digits (the "division") decide its section letter.
"""

from __future__ import annotations

# (first division, last division, section letter, plain-English name)
_SECTIONS: list[tuple[int, int, str, str]] = [
    (1, 3, "A", "Agriculture, forestry & fishing"),
    (5, 9, "B", "Mining & quarrying"),
    (10, 33, "C", "Manufacturing"),
    (35, 35, "D", "Energy supply"),
    (36, 39, "E", "Water, waste & recycling"),
    (41, 43, "F", "Construction"),
    (45, 47, "G", "Retail, wholesale & motor trade"),
    (49, 53, "H", "Transport & storage"),
    (55, 56, "I", "Hospitality & food"),
    (58, 63, "J", "Tech, media & communications"),
    (64, 66, "K", "Finance & insurance"),
    (68, 68, "L", "Property"),
    (69, 75, "M", "Professional & scientific services"),
    (77, 82, "N", "Admin & support services"),
    (84, 84, "O", "Public administration"),
    (85, 85, "P", "Education"),
    (86, 88, "Q", "Health & social care"),
    (90, 93, "R", "Arts, entertainment & recreation"),
    (94, 96, "S", "Other services"),
    (97, 98, "T", "Household activities"),
    (99, 99, "U", "Extraterritorial organisations"),
]

DORMANT_CODES = {"99999"}
NON_TRADING_CODES = {"74990"}
UNKNOWN_SECTOR = "Not stated"
DORMANT_SECTOR = "Dormant company"


def sector_for_code(code: str | None) -> str:
    """Return the plain-English sector for one SIC code."""
    if not code:
        return UNKNOWN_SECTOR
    code = code.strip()
    if code in DORMANT_CODES:
        return DORMANT_SECTOR
    if len(code) < 2 or not code[:2].isdigit():
        return UNKNOWN_SECTOR
    division = int(code[:2])
    for low, high, _letter, name in _SECTIONS:
        if low <= division <= high:
            return name
    return UNKNOWN_SECTOR


def primary_sector(codes: list[str] | None) -> str:
    """A company can list up to four SIC codes; the first is treated as primary."""
    if not codes:
        return UNKNOWN_SECTOR
    return sector_for_code(codes[0])


def is_dormant(codes: list[str] | None) -> bool:
    return bool(codes) and any(c.strip() in DORMANT_CODES for c in codes)
