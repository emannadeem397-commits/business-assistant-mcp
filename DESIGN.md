# Design Notes

## 1. Architecture

The project is split into two layers.

- **`inventory.py`** holds all business rules and input validation. It has no
  MCP imports, so it can be tested without starting a server.
- **`server.py`** declares the MCP tools and converts the logic's exceptions
  into structured responses. It contains no business rules.

This means a change to a stock rule touches one file, and the tests cover that
file directly.

## 2. Key decisions

**Stock status is derived, not stored.** Each product's status (`in_stock`,
`low_stock`, `out_of_stock`) is calculated from `stock` and `reorder_level` on
every call. Storing it would allow the status and the quantity to disagree
after an update.

**Structured success and error responses.** Every tool returns
`{"ok": ..., ...}`. The assistant can tell "no such SKU" apart from "bad input"
and explain each to the user, instead of parsing free-text error strings.

**Expected errors vs. unexpected errors.** Bad input and unknown SKUs are
expected, so they return clear messages. Anything unexpected is logged with a
full traceback on stderr, but the client receives only a generic message.
This keeps file paths and internal details out of the AI's context.

**Data loaded once, validated at startup.** The JSON file is read on first use
and checked for missing fields, negative numbers and duplicate SKUs. A broken
data file fails early with a clear message, not halfway through a sales query.

**stdio-safe logging.** The stdio transport uses stdout for protocol messages,
so the server never prints there. All logs go to stderr.

**Sales window anchored to the data.** `sales_summary` ends at the latest sale
date in the file, not today's date. Without this, a sample dataset would show
zero sales on any day after its last record, which is confusing when testing.
The trade-off is that for a live system the window should be anchored to the
current date instead. That is a one-line change, and I'd make it before any
real deployment.

## 3. Input validation

| Input | Rule |
|---|---|
| Text (query, SKU) | Must be a string, not empty after trimming, length-limited (query 100, SKU 32) |
| SKU | Letters, digits and hyphens only, so it cannot carry spaces or injection-style characters |
| Integers (threshold, days) | Must be whole numbers within a range; `bool` is rejected explicitly, since Python treats `True` as `1` |

Validation happens in the logic layer, so it applies no matter how a tool is
called.

## 4. Security considerations

- **No write tools.** The assistant can read inventory but cannot change stock,
  prices or sales. This limits the damage a bad prompt can cause.
- **No file paths from the client.** The data file is set by the operator
  through an environment variable, not by a tool argument. A client cannot ask
  the server to read arbitrary files.
- **No string-built queries.** Data is held in memory and filtered in Python,
  so there is no SQL to inject into.
- **Error messages are controlled.** Only deliberate messages reach the client.
- **Known limits.** There is no authentication, since this runs locally over
  stdio. A networked deployment would need authentication and access control.
  The JSON file is read without size limits, which is acceptable for a small
  shop but not for very large files.

## 5. Testing

`tests/test_inventory.py` contains 39 tests covering:

- Search matching, empty results and invalid queries
- Status rules at the boundaries (stock 0, stock equal to reorder level)
- Case-insensitive SKU lookup and rejection of malformed SKUs
- Custom low-stock thresholds and rejection of non-integer or negative values
- Summary arithmetic and the sales date window
- Duplicate SKU and missing-field detection in the data file
- The MCP wrapper hiding internal error details

Run them with `python -m pytest -v`.

## 6. What I would add next

- Write tools to record a sale and reduce stock, with a transaction so stock
  cannot go negative.
- A database (SQLite) in place of the JSON file, once data changes often.
- Sales windows relative to today's date, with a configurable timezone.
- A test that starts the server and calls each tool over stdio.

## 7. AI usage disclosure

*(Fill this in honestly before submitting. Example:)*

I used an AI assistant to help draft the initial project structure and some
test cases. I reviewed and ran every test, changed the validation rules and
error handling myself, and can explain each function in the codebase. The
sales date-window decision in section 2 was mine after I saw the sample
data produce zero sales for later dates.
