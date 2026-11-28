"""Require a unique source anchor before changing a disposable QA export."""


def replace(text: str, before: str, after: str) -> str:
    if text.count(before) != 1:
        raise ValueError(f"unrecognized QA patch context: {before}")
    return text.replace(before, after)
