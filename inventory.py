"""Business logic for the inventory and sales assistant.

This module has no MCP imports, so every rule here can be tested directly
without starting a server. The MCP layer in server.py only wraps these
functions and converts their errors into structured responses.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

MAX_QUERY_LENGTH = 100
MAX_SKU_LENGTH = 32
MAX_SUMMARY_DAYS = 365
DEFAULT_SUMMARY_DAYS = 30
SKU_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")


class ValidationError(ValueError):
    """The caller sent input that is malformed or out of range."""


class NotFoundError(LookupError):
    """The requested SKU does not exist in the inventory."""


def _require_text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be text.")
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"'{field}' must not be empty.")
    if len(cleaned) > max_length:
        raise ValidationError(f"'{field}' must be at most {max_length} characters.")
    return cleaned


def _require_int(value: Any, field: str, minimum: int, maximum: int | None = None) -> int:
    # bool is a subclass of int in Python, so reject it explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"'{field}' must be a whole number.")
    if value < minimum:
        raise ValidationError(f"'{field}' must be at least {minimum}.")
    if maximum is not None and value > maximum:
        raise ValidationError(f"'{field}' must be at most {maximum}.")
    return value


def _status(stock: int, reorder_level: int) -> str:
    if stock == 0:
        return "out_of_stock"
    if stock <= reorder_level:
        return "low_stock"
    return "in_stock"


def _summary(product: dict) -> dict:
    return {
        "sku": product["sku"],
        "name": product["name"],
        "category": product["category"],
        "unit_price": product["unit_price"],
    }


class InventoryStore:
    """Holds products and sales in memory and answers questions about them."""

    def __init__(self, products: list[dict], sales: list[dict]) -> None:
        self._products: dict[str, dict] = {}
        for product in products:
            key = product["sku"].upper()
            if key in self._products:
                raise ValueError(f"Duplicate SKU in data: {product['sku']}")
            self._products[key] = product
        self._sales = sales

    @classmethod
    def from_file(cls, path: str | Path) -> "InventoryStore":
        """Load and validate the JSON data file."""
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        products = raw.get("products", [])
        sales = raw.get("sales", [])
        for product in products:
            for field in ("sku", "name", "category", "unit_price", "stock", "reorder_level"):
                if field not in product:
                    raise ValueError(f"Product {product.get('sku', '?')} is missing '{field}'.")
            if product["stock"] < 0 or product["reorder_level"] < 0:
                raise ValueError(f"Product {product['sku']} has a negative stock or reorder level.")
        for sale in sales:
            for field in ("sku", "quantity", "unit_price", "date"):
                if field not in sale:
                    raise ValueError(f"A sale record is missing '{field}'.")
        return cls(products, sales)

    # ----- helpers -------------------------------------------------------

    def _get(self, sku: Any) -> dict:
        clean = _require_text(sku, "sku", MAX_SKU_LENGTH)
        if not SKU_PATTERN.match(clean):
            raise ValidationError("'sku' may contain only letters, digits and hyphens.")
        product = self._products.get(clean.upper())
        if product is None:
            raise NotFoundError(f"No product with SKU '{clean}'.")
        return product

    # ----- tools ---------------------------------------------------------

    def search_products(self, query: Any) -> list[dict]:
        """Find products whose name, SKU or category contains the query."""
        text = _require_text(query, "query", MAX_QUERY_LENGTH).lower()
        matches = [
            _summary(p)
            for p in self._products.values()
            if text in p["name"].lower()
            or text in p["sku"].lower()
            or text in p["category"].lower()
        ]
        return sorted(matches, key=lambda p: p["sku"])

    def get_product_details(self, sku: Any) -> dict:
        """Full details for one product, including its current stock status."""
        product = self._get(sku)
        return {
            **_summary(product),
            "stock": product["stock"],
            "reorder_level": product["reorder_level"],
            "status": _status(product["stock"], product["reorder_level"]),
        }

    def check_availability(self, sku: Any) -> dict:
        """Stock quantity and whether the product can be sold right now."""
        product = self._get(sku)
        return {
            "sku": product["sku"],
            "name": product["name"],
            "stock": product["stock"],
            "available": product["stock"] > 0,
            "status": _status(product["stock"], product["reorder_level"]),
        }

    def low_stock_products(self, threshold: Any = None) -> list[dict]:
        """Products at or below their reorder level, or at or below a custom threshold."""
        if threshold is not None:
            threshold = _require_int(threshold, "threshold", minimum=0)
        results = []
        for product in self._products.values():
            limit = product["reorder_level"] if threshold is None else threshold
            if product["stock"] <= limit:
                results.append({
                    "sku": product["sku"],
                    "name": product["name"],
                    "stock": product["stock"],
                    "reorder_level": product["reorder_level"],
                    "status": _status(product["stock"], product["reorder_level"]),
                })
        return sorted(results, key=lambda p: (p["stock"], p["sku"]))

    def inventory_summary(self) -> dict:
        """Snapshot of the whole catalogue: counts, stock value and problem items."""
        products = list(self._products.values())
        statuses = [_status(p["stock"], p["reorder_level"]) for p in products]
        return {
            "total_products": len(products),
            "total_units": sum(p["stock"] for p in products),
            "stock_value": round(sum(p["stock"] * p["unit_price"] for p in products), 2),
            "in_stock": statuses.count("in_stock"),
            "low_stock": statuses.count("low_stock"),
            "out_of_stock": statuses.count("out_of_stock"),
        }

    def sales_summary(self, days: Any = None) -> dict:
        """Revenue and units sold over the last N days.

        The window ends at the most recent sale date in the data, so results
        are stable for the sample dataset. Pass a different dataset to change it.
        """
        window = DEFAULT_SUMMARY_DAYS if days is None else _require_int(
            days, "days", minimum=1, maximum=MAX_SUMMARY_DAYS
        )
        if not self._sales:
            return {"days": window, "period_start": None, "period_end": None,
                    "units_sold": 0, "revenue": 0.0, "top_products": []}

        end = max(date.fromisoformat(s["date"]) for s in self._sales)
        start = end - timedelta(days=window - 1)
        in_window = [s for s in self._sales
                     if start <= date.fromisoformat(s["date"]) <= end]

        revenue = 0.0
        units = 0
        per_sku: dict[str, dict] = {}
        for sale in in_window:
            line = sale["quantity"] * sale["unit_price"]
            revenue += line
            units += sale["quantity"]
            entry = per_sku.setdefault(sale["sku"], {"sku": sale["sku"], "units": 0, "revenue": 0.0})
            entry["units"] += sale["quantity"]
            entry["revenue"] += line

        top = sorted(per_sku.values(), key=lambda e: e["revenue"], reverse=True)[:3]
        for entry in top:
            entry["revenue"] = round(entry["revenue"], 2)
            name = self._products.get(entry["sku"].upper(), {}).get("name", "Unknown product")
            entry["name"] = name

        return {
            "days": window,
            "period_start": start.isoformat(),
            "period_end": end.isoformat(),
            "units_sold": units,
            "revenue": round(revenue, 2),
            "top_products": top,
        }
