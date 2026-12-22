# Real Estate Evaluator

Local worksheet for scoring a purchase, a flip, or an occupant lease-versus-buy comparison.

The calculation engine uses only the Python standard library. Saved deals are JSON files in `projects`.

## Run

Python 3.13 or newer:

```text
python launch.pyw
```

That starts a server on `127.0.0.1` near port 8765 and opens the worksheet in the browser. Leave the small window open while you use the page. Quit on that window stops the server.

## Tests

```text
python test_engine.py
```

## Sample deals

The files in `projects` are city-average examples for Irvine and Raleigh, not individual listings.
