"""The table text filter of the dashboard (frontend/src/util/textFilter.ts) for server-paged tables.

Same rules: patterns separated by commas or semicolons, any positive pattern matches; text without `*`/`?`
matches anywhere (case-insensitive); with a wildcard the pattern covers a whole word (`LK*`); a leading `-`
excludes. Registered as the SQLite function text_match(query, text, ...) so that paging and counts stay exact.
"""

import re
from functools import lru_cache

_WORD = r'[^\w]|_'


def _compile(raw):
    text = raw.lower()
    if '*' not in text and '?' not in text:
        return lambda value: text in value
    body = ''.join('.*' if c == '*' else '.' if c == '?' else re.escape(c) for c in text)
    expression = re.compile(rf'(?:^|{_WORD}){body}(?:$|{_WORD})', re.S)
    return lambda value: expression.search(value) is not None


@lru_cache(maxsize=64)
def matcher(query):
    """A function of texts that is True when they match `query`; None for an empty query."""
    include, exclude = [], []
    for part in (p.strip() for p in re.split(r'[,;]', query or '')):
        if not part or part == '-':
            continue
        if part.startswith('-'):
            exclude.append(_compile(part[1:].strip()))
        else:
            include.append(_compile(part))
    if not include and not exclude:
        return None

    def matches(*texts):
        value = ' \x00 '.join(str(t) for t in texts if t not in (None, '')).lower()
        if any(p(value) for p in exclude):
            return False
        return not include or any(p(value) for p in include)
    return matches


def text_match(query, *texts):
    test = matcher(query)
    return 1 if test is None or test(*texts) else 0


def register(connection):
    """Make text_match(query, text, ...) available on a SQLite connection (deterministic, any number of texts)."""
    connection.create_function('text_match', -1, text_match, deterministic=True)
