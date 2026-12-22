"""Links that come from the data go to the page only when they are web links."""

from urllib.parse import urlparse


def safe_url(url: str | None) -> str | None:
    """The URL when it is http(s), else None: a `javascript:` link in the data must never become a clickable link."""
    if not url:
        return None
    return url if urlparse(url.strip()).scheme.lower() in ("http", "https") else None
