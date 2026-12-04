import re


def slugify(title):
    """Lower-case URL slug: words joined by single hyphens, punctuation removed."""
    cleaned = re.sub(r"[^a-z0-9\s-]", "", title.lower())
    return "-".join(cleaned.split())
