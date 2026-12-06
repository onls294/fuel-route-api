"""Place-name normalization shared by the data import and the request geocoder.

The fuel CSV and the US Census Gazetteer spell the same town differently
("Saint Cloud" vs "St. Cloud city", "Indianapolis" vs "Indianapolis city (balance)").
Both sides go through `name_keys` so they meet on the same lookup keys.
"""

import re

US_STATES = {
    'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'DC', 'FL', 'GA', 'HI', 'ID', 'IL', 'IN',
    'IA', 'KS', 'KY', 'LA', 'ME', 'MD', 'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH',
    'NJ', 'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC', 'SD', 'TN', 'TX', 'UT',
    'VT', 'VA', 'WA', 'WV', 'WI', 'WY',
}

# Legal/statistical suffixes the Census appends to place and county-subdivision names.
_CENSUS_SUFFIX = re.compile(
    r'\s+(city|town|village|cdp|borough|municipality|township|charter township|ccd|'
    r'precinct|district|plantation|gore|grant|location|purchase|unorganized territory|'
    r'census subarea|city and borough|comunidad|zona urbana)$'
)
_GOVERNMENT_TAIL = re.compile(r'\s+(consolidated|unified|metropolitan|metro) government.*$')
_PREFIXES = ((r'\bsaint\b', 'st'), (r'\bsainte\b', 'ste'), (r'\bfort\b', 'ft'), (r'\bmount\b', 'mt'))


def basic(name: str) -> str:
    """Lowercase, drop punctuation and unify common abbreviations."""
    s = name.lower().replace('.', '').replace("'", '').replace('-', ' ')
    s = s.replace('(balance)', '')
    for pattern, repl in _PREFIXES:
        s = re.sub(pattern, repl, s)
    return re.sub(r'\s+', ' ', s).strip()


def name_keys(name: str) -> set[str]:
    """Every key under which a name should be findable.

    "Oklahoma City city" -> {"oklahoma city city", "oklahoma city"}; a suffix is only
    stripped once, so "Oklahoma City" itself is kept intact.
    """
    full = basic(name)
    keys = {full}
    stripped = _GOVERNMENT_TAIL.sub('', full)
    stripped = _CENSUS_SUFFIX.sub('', stripped)
    keys.add(stripped)
    # "Augusta-Richmond County" -> also "augusta"
    if '-' in name:
        keys.add(basic(name.split('-')[0]))
    return {k for k in keys if k}


def display_name(census_name: str) -> str:
    """Human-readable Census name without the legal suffix."""
    keys = name_keys(census_name)
    shortest = min(keys, key=len)
    return shortest.title()
