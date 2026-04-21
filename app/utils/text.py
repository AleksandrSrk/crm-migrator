import re


_RE_SPACES = re.compile(r"[ \t\u00A0]+")
_RE_MANY_NEWLINES = re.compile(r"\n{3,}")


def normalize_text(text: str | None, *, max_len: int = 5000) -> str:
    """
    Normalizes user-visible text for stable rendering.

    - normalizes CRLF/CR to LF
    - replaces <br> with newline
    - collapses spaces/tabs/NBSP
    - collapses 3+ newlines into 2
    - trims, and limits length
    """
    if not text:
        return ""

    s = str(text)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = s.replace("<br>", "\n").replace("<br/>", "\n").replace("<br />", "\n")
    s = _RE_SPACES.sub(" ", s)
    s = _RE_MANY_NEWLINES.sub("\n\n", s)
    s = s.strip()

    if max_len and len(s) > max_len:
        s = s[:max_len]
    return s

