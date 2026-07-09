"""Public-profile helpers — GitHub URL normalization (DECISIONS D4, CONTRACTS C3).

The profile editor accepts a GitHub link in two forms:

- a full ``https://github.com/<handle>[/...]`` URL, or
- a bare ``<handle>`` (optionally ``@``-prefixed).

Both are normalized to the canonical ``https://github.com/<handle>`` so the
public profile always renders a clean, safe link. Any other host, or a handle
that violates GitHub's rules, is rejected so we never store an arbitrary URL and
render it as "their GitHub". An empty / whitespace-only value clears the field.

``normalize_github_url`` is a pure function (no DB) so it can be unit-tested
directly and reused by the ``PATCH /users/me`` router, which maps
:class:`GithubUrlError` to a 422 with a user-facing message.
"""

import re
from urllib.parse import urlparse

# GitHub usernames: 1..39 chars, alphanumeric or single hyphens. We accept the
# same charset for the leading path segment of a full URL. (GitHub also forbids
# leading/trailing hyphens; we keep the check lenient — the goal is to reject
# arbitrary hosts/garbage, not to perfectly mirror GitHub's signup validator.)
_HANDLE_RE = re.compile(r"^[A-Za-z0-9-]{1,39}$")

# Hosts we treat as canonical GitHub.
_GITHUB_HOSTS = frozenset({"github.com", "www.github.com"})

#: The exact 422 copy (CONTRACTS C3 / DECISIONS D4).
GITHUB_ERROR_DETAIL = "Enter a GitHub profile URL or username"


class GithubUrlError(ValueError):
    """Raised when a GitHub value is neither a valid handle nor a github.com URL."""

    def __init__(self, message: str = GITHUB_ERROR_DETAIL) -> None:
        super().__init__(message)


def normalize_github_url(raw: str | None) -> str | None:
    """Normalize a GitHub handle/URL to ``https://github.com/<handle>``.

    Returns ``None`` for an empty / whitespace-only input (clears the field).
    Raises :class:`GithubUrlError` for a non-github host or an invalid handle.
    """
    if raw is None:
        return None
    value = raw.strip()
    if not value:
        return None

    # Bare handle (accept a friendly leading "@").
    candidate = value[1:] if value.startswith("@") else value
    if _HANDLE_RE.fullmatch(candidate):
        return f"https://github.com/{candidate}"

    # Full URL form. Prepend a scheme if the user typed "github.com/handle" so
    # urlparse populates netloc rather than folding it into the path.
    to_parse = value if "//" in value else f"https://{value}"
    parsed = urlparse(to_parse)
    host = (parsed.netloc or "").lower()
    # Strip a possible ``user:pass@`` / port so only the bare host is compared.
    host = host.rsplit("@", 1)[-1].split(":", 1)[0]
    if host in _GITHUB_HOSTS:
        segments = [seg for seg in parsed.path.split("/") if seg]
        if segments and _HANDLE_RE.fullmatch(segments[0]):
            return f"https://github.com/{segments[0]}"

    raise GithubUrlError()
