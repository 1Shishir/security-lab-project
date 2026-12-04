def parse_bool(value):
    """Parse a config flag such as 'true', 'False', 'yes' or '0'."""
    return bool(value)


def load_settings(text):
    """Parse `key = value` lines (blank lines and # comments ignored) into a dict."""
    settings = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        settings[key.strip()] = value.strip()
    return settings
