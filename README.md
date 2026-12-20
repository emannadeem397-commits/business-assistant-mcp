# Business Inventory & Sales MCP Assistant

A small Model Context Protocol (MCP) server that lets an AI assistant search a
retail product catalogue, check stock, find items that need reordering, and
summarise inventory and sales.

## Features

| Tool | What it does |
|---|---|
| `search_products` | Find products by name, SKU or category |
| `get_product_details` | Full details and stock status for one SKU |
| `check_availability` | Stock quantity and whether the item can be sold now |
| `list_low_stock` | Products at or below their reorder level (or a custom threshold) |
| `inventory_summary` | Product counts, total units, stock value, problem items |
| `sales_summary` | Units sold, revenue and top products over the last N days |

Every tool returns a consistent shape:

```json
{"ok": true, "data": {...}}
{"ok": false, "error": "not_found", "message": "No product with SKU 'SKU-9999'."}
```

Error types are `invalid_input`, `not_found` and `internal_error`.

## Setup

Requires Python 3.10 or newer.

```bash
git clone <your-repo-url>
cd business-assistant-mcp
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running the tests

```bash
python -m pytest -v
```

## Running the server

```bash
python server.py
```

To use your own data, set `INVENTORY_DATA` to a JSON file with the same shape
as `data/sample_data.json`:

```bash
INVENTORY_DATA=/path/to/my_store.json python server.py
```

## Connecting to an MCP client

Add the server to your client's configuration. For Claude Desktop, edit
`claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "business-assistant": {
      "command": "/absolute/path/to/business-assistant-mcp/.venv/bin/python",
      "args": ["/absolute/path/to/business-assistant-mcp/server.py"],
      "env": { "INVENTORY_DATA": "/absolute/path/to/business-assistant-mcp/data/sample_data.json" }
    }
  }
}
```

Restart the client, then ask something like *"Which products are low on stock?"*

You can also test it directly with the MCP Inspector:

```bash
npx @modelcontextprotocol/inspector .venv/bin/python server.py
```

## Data format

```json
{
  "products": [
    {"sku": "SKU-1001", "name": "Ceramic Coffee Mug", "category": "Kitchen",
     "unit_price": 4.50, "stock": 42, "reorder_level": 10}
  ],
  "sales": [
    {"sku": "SKU-1001", "quantity": 4, "unit_price": 4.50, "date": "2026-12-01"}
  ]
}
```

A product is `out_of_stock` when stock is 0, `low_stock` when stock is at or
below its reorder level, and `in_stock` otherwise.

## Project layout

```
server.py            MCP layer: tool definitions and error wrapping
inventory.py         Business logic and input validation (no MCP imports)
data/sample_data.json  Sample catalogue and sales
tests/test_inventory.py  39 tests for logic, validation and error handling
DESIGN.md            Technical decisions, security notes, and AI usage disclosure
```
