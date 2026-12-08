"""SQL query helper utilities."""


def escape_like(value: str, escape_char: str = "\\") -> str:
    """Escape SQL LIKE/ILIKE pattern metacharacters (\\, %, _) for literal matching."""
    return (
        value.replace(escape_char, escape_char + escape_char)
        .replace("%", f"{escape_char}%")
        .replace("_", f"{escape_char}_")
    )
