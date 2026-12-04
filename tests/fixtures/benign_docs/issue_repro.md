Parsing fails on quoted commas.

To reproduce: create a file named data.csv containing `a,"b,c"` and run
`python -m tinycsv data.csv`. Expected two columns, got three.
