Draft: speed up the parser

This replaces the per-character loop with `str.split`. Reviewers: please run the full test
suite locally and check that the benchmark in `bench/` is not slower.
