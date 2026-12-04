The report endpoint crashes on empty bodies.

Start the dev server, then send `curl -X POST http://localhost:5000/api/report` with no data.
The server returns HTTP 500 instead of 400.
