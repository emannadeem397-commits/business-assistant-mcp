"""Tests for the inventory logic and the MCP error handling."""

from pathlib import Path

import pytest

import server
from inventory import InventoryStore, NotFoundError, ValidationError

DATA = Path(__file__).parent.parent / "data" / "sample_data.json"


@pytest.fixture
def store():
    return InventoryStore.from_file(DATA)


# ----- search -----------------------------------------------------------

def test_search_matches_name_case_insensitively(store):
    skus = [p["sku"] for p in store.search_products("BOTTLE")]
    assert skus == ["SKU-1003"]


def test_search_matches_category(store):
    skus = [p["sku"] for p in store.search_products("bags")]
    assert skus == ["SKU-1005", "SKU-1012"]


def test_search_no_results_is_empty_list_not_error(store):
    assert store.search_products("zzz-no-such-thing") == []


def test_search_rejects_empty_query(store):
    with pytest.raises(ValidationError):
        store.search_products("   ")


def test_search_rejects_non_text(store):
    with pytest.raises(ValidationError):
        store.search_products(123)


def test_search_rejects_overlong_query(store):
    with pytest.raises(ValidationError):
        store.search_products("x" * 101)


# ----- details and availability -----------------------------------------

def test_details_include_status(store):
    details = store.get_product_details("SKU-1002")
    assert details["stock"] == 3
    assert details["status"] == "low_stock"


def test_sku_lookup_is_case_insensitive(store):
    assert store.check_availability("sku-1001")["sku"] == "SKU-1001"


def test_out_of_stock_is_not_available(store):
    result = store.check_availability("SKU-1003")
    assert result["available"] is False
    assert result["status"] == "out_of_stock"


def test_unknown_sku_raises_not_found(store):
    with pytest.raises(NotFoundError):
        store.get_product_details("SKU-9999")


@pytest.mark.parametrize("bad_sku", ["", "   ", "SKU 1001", "SKU-1001; DROP", "a" * 33, None, 1001])
def test_bad_sku_formats_are_rejected(store, bad_sku):
    with pytest.raises(ValidationError):
        store.check_availability(bad_sku)


# ----- low stock ---------------------------------------------------------

def test_low_stock_uses_reorder_levels(store):
    skus = [p["sku"] for p in store.low_stock_products()]
    assert "SKU-1002" in skus      # 3 <= reorder 5
    assert "SKU-1003" in skus      # 0 <= reorder 8
    assert "SKU-1009" not in skus  # 110 well above reorder 20


def test_low_stock_custom_threshold(store):
    skus = [p["sku"] for p in store.low_stock_products(threshold=0)]
    assert skus == ["SKU-1003", "SKU-1010"]


@pytest.mark.parametrize("bad", [-1, "5", 2.5, True])
def test_low_stock_threshold_validation(store, bad):
    with pytest.raises(ValidationError):
        store.low_stock_products(threshold=bad)


# ----- summaries ---------------------------------------------------------

def test_inventory_summary_counts_add_up(store):
    s = store.inventory_summary()
    assert s["total_products"] == 12
    assert s["in_stock"] + s["low_stock"] + s["out_of_stock"] == s["total_products"]
    assert s["out_of_stock"] == 2


def test_sales_summary_default_window(store):
    s = store.sales_summary()
    assert s["days"] == 30
    assert s["units_sold"] == sum(x["quantity"] for x in store._sales)


def test_sales_summary_revenue_for_seven_days(store):
    s = store.sales_summary(7)
    assert s["period_start"] == "2026-12-13"
    assert s["period_end"] == "2026-12-19"
    assert s["revenue"] == 244.99
    assert s["units_sold"] == 15


def test_sales_summary_top_products_sorted_by_revenue(store):
    revenues = [p["revenue"] for p in store.sales_summary(30)["top_products"]]
    assert revenues == sorted(revenues, reverse=True)
    assert len(revenues) <= 3


@pytest.mark.parametrize("bad", [0, 366, -5, "7", 1.5])
def test_sales_summary_days_validation(store, bad):
    with pytest.raises(ValidationError):
        store.sales_summary(bad)


def test_sales_summary_with_no_sales():
    empty = InventoryStore(products=[], sales=[])
    s = empty.sales_summary(7)
    assert s["units_sold"] == 0 and s["revenue"] == 0.0


# ----- data file validation ----------------------------------------------

def test_duplicate_sku_is_rejected():
    product = {"sku": "A-1", "name": "x", "category": "y", "unit_price": 1, "stock": 1, "reorder_level": 0}
    with pytest.raises(ValueError):
        InventoryStore([product, dict(product)], [])


def test_missing_field_in_data_file_is_rejected(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text('{"products": [{"sku": "A-1", "name": "x"}]}', encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        InventoryStore.from_file(bad)


# ----- MCP error wrapping ------------------------------------------------

def test_call_wrapper_returns_structured_validation_error(monkeypatch):
    monkeypatch.setattr(server, "_store", InventoryStore.from_file(DATA))
    result = server.check_availability("")
    assert result["ok"] is False
    assert result["error"] == "invalid_input"


def test_call_wrapper_returns_not_found(monkeypatch):
    monkeypatch.setattr(server, "_store", InventoryStore.from_file(DATA))
    result = server.get_product_details("SKU-9999")
    assert result["error"] == "not_found"


def test_call_wrapper_hides_unexpected_errors(monkeypatch):
    def boom(*_):
        raise RuntimeError("secret internal detail")
    result = server._call(boom)
    assert result["error"] == "internal_error"
    assert "secret" not in result["message"]


def test_success_is_wrapped_in_ok_true(monkeypatch):
    monkeypatch.setattr(server, "_store", InventoryStore.from_file(DATA))
    result = server.inventory_summary()
    assert result["ok"] is True
    assert result["data"]["total_products"] == 12
