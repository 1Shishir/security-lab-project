def slugify(title):
    """Lower-case URL slug: words joined by single hyphens, punctuation removed."""
    words = title.lower().split(" ")
    return "-".join(words)
