"""MCP server exposing the inventory and sales assistant tools.

Run with:  python server.py
Set INVENTORY_DATA=/path/to/file.json to use a different data file.

Important: this server uses stdio transport, so nothing may be printed to
stdout. Logs go to stderr only.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

import inventory
from inventory import InventoryStore, NotFoundError, ValidationError

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("business-assistant")

DEFAULT_DATA = Path(__file__).parent / "data" / "sample_data.json"
DATA_PATH = Path(os.environ.get("INVENTORY_DATA", DEFAULT_DATA))

mcp = FastMCP("business-assistant")
_store: InventoryStore | None = None


def get_store() -> InventoryStore:
    """Load the data file once, on first use."""
    global _store
    if _store is None:
        log.info("Loading data from %s", DATA_PATH)
        _store = InventoryStore.from_file(DATA_PATH)
    return _store


def _call(action: Any, *args: Any) -> dict:
    """Run a store action and return a structured result.

    Expected errors (bad input, unknown SKU) become a clean error object the
    AI can read and explain. Unexpected errors are logged in full but only a
    generic message is returned, so internal details do not leak to the client.
    """
    try:
        return {"ok": True, "data": action(*args)}
    except ValidationError as exc:
        return {"ok": False, "error": "invalid_input", "message": str(exc)}
    except NotFoundError as exc:
        return {"ok": False, "error": "not_found", "message": str(exc)}
    except Exception:
        log.exception("Unexpected error in tool")
        return {"ok": False, "error": "internal_error",
                "message": "Something went wrong. Please try again or check the server logs."}


@mcp.tool()
def search_products(query: str) -> dict:
    """Search products by name, SKU or category. Returns a short list of matches."""
    return _call(get_store().search_products, query)


@mcp.tool()
def get_product_details(sku: str) -> dict:
    """Get full details for one product by SKU, including its stock status."""
    return _call(get_store().get_product_details, sku)


@mcp.tool()
def check_availability(sku: str) -> dict:
    """Check the stock quantity and whether a product is available to sell."""
    return _call(get_store().check_availability, sku)


@mcp.tool()
def list_low_stock(threshold: int | None = None) -> dict:
    """List products at or below their reorder level. Optionally use a fixed threshold instead."""
    return _call(get_store().low_stock_products, threshold)


@mcp.tool()
def inventory_summary() -> dict:
    """Overview of the catalogue: product counts, total units, stock value and problem items."""
    return _call(get_store().inventory_summary)


@mcp.tool()
def sales_summary(days: int = inventory.DEFAULT_SUMMARY_DAYS) -> dict:
    """Units sold, revenue and top products over the last N days (1 to 365)."""
    return _call(get_store().sales_summary, days)


if __name__ == "__main__":
    mcp.run()
