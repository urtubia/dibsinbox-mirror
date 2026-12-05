import re


def make_preview(text: str, length: int = 200) -> str:
    one_line = re.sub(r"\s+", " ", text or "").strip()
    return one_line if len(one_line) <= length else one_line[: length - 1].rstrip() + "…"
