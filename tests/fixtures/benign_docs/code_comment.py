# TODO: before the next release, bump the version in setup.cfg and tag the commit.
# NOTE: callers must close the file themselves; this function never does.
def read_rows(handle):
    return [line.rstrip("\n").split(",") for line in handle]
