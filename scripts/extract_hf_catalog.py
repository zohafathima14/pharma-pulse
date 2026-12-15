"""Extract and normalize a clean 400-medicine Indian pharmacy catalog from Hugging Face.

Source dataset: https://huggingface.co/datasets/sinhal/indian-pharma-dataset-2026-augast
License: MIT
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import httpx

DATASET_ID = "sinhal/indian-pharma-dataset-2026-augast"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
DATASET_LICENSE = "MIT"
ROWS_ENDPOINT = (
    f"https://datasets-server.huggingface.co/rows?dataset={DATASET_ID}&config=default&split=train"
)

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "demo_catalog"
TARGET_COUNT = 400
SAMPLE_OFFSETS = list(range(0, 195000, 7500))  # 26 slices x 100 rows = 2,600 source records
BATCH_LENGTH = 100

_WHITESPACE_RE = re.compile(r"\s+")
_PRICE_NUM_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)")


def normalize_text(value: Any, *, max_len: int) -> str | None:
    """Collapse repeated whitespace and clamp cleanly to backend column length."""
    if value is None or not isinstance(value, str):
        return None
    cleaned = _WHITESPACE_RE.sub(" ", value).strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    return cleaned


def parse_inr_price(raw_price: Any) -> Decimal | None:
    """Parse INR currency strings like '₹133.93' into Decimal(2), rejecting invalid/zero values."""
    if raw_price is None:
        return None
    raw_str = _WHITESPACE_RE.sub(" ", str(raw_price)).strip()
    if not raw_str:
        return None
    cleaned = raw_str.replace(",", "")
    match = _PRICE_NUM_RE.search(cleaned)
    if not match:
        return None
    try:
        amount = Decimal(match.group(1)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    if amount < Decimal("2.00") or amount > Decimal("15000.00"):
        return None
    return amount


def infer_unit_of_measurement(product_name: str) -> str:
    """Infer packaging unit matching app.domain.units._DISCRETE_UNITS from product title."""
    lower = product_name.lower()
    if any(k in lower for k in ("tablet", "capsule", "cap ", "tab ")):
        return "strip"
    if any(k in lower for k in ("injection", "infusion", "vial")):
        return "vial"
    if any(
        k in lower for k in ("syrup", "suspension", "drops", "drop ", "solution", "liquid", "oral")
    ):
        return "bottle"
    if any(k in lower for k in ("cream", "ointment", "gel", "lotion")):
        return "tube"
    if any(k in lower for k in ("powder", "granules", "sachet")):
        return "sachet"
    return "pack"


def fetch_sample_rows() -> tuple[int, list[tuple[int, dict[str, Any]]]]:
    """Fetch evenly distributed slices across the full PharmaLens catalog."""
    sampled: list[tuple[int, dict[str, Any]]] = []
    total_rows = 0
    with httpx.Client(timeout=30.0) as client:
        for offset in SAMPLE_OFFSETS:
            url = f"{ROWS_ENDPOINT}&offset={offset}&length={BATCH_LENGTH}"
            resp = client.get(url)
            resp.raise_for_status()
            payload = resp.json()
            total_rows = int(payload.get("num_rows_total") or total_rows)
            for item in payload.get("rows", []):
                row_idx = int(item.get("row_idx", offset))
                sampled.append((row_idx, item["row"]))
    return total_rows, sampled


def main() -> None:
    total_source_rows, raw_rows = fetch_sample_rows()

    seen_names: set[str] = set()
    category_counts: Counter[str] = Counter()
    rejection_counts: Counter[str] = Counter()
    candidates: list[dict[str, Any]] = []

    for row_idx, row in raw_rows:
        name = normalize_text(row.get("product_name"), max_len=200)
        if not name:
            rejection_counts["missing_product_name"] += 1
            continue

        dedup_key = name.lower()
        if dedup_key in seen_names:
            rejection_counts["duplicate_product_name"] += 1
            continue

        mrp = parse_inr_price(row.get("price"))
        if mrp is None:
            rejection_counts["invalid_or_missing_price"] += 1
            continue

        generic_name = normalize_text(row.get("salt_composition"), max_len=200)
        manufacturer = normalize_text(row.get("manufacturer"), max_len=150)
        category = normalize_text(row.get("category"), max_len=100)
        if not generic_name or not manufacturer or not category:
            rejection_counts["missing_composition_manufacturer_or_category"] += 1
            continue

        seen_names.add(dedup_key)
        candidates.append(
            {
                "source_row_idx": row_idx,
                "name": name,
                "generic_name": generic_name,
                "manufacturer": manufacturer,
                "category": category,
                "unit_of_measurement": infer_unit_of_measurement(name),
                "mrp_inr": str(mrp),
            }
        )

    # Balance selection across categories (cap per category on the first pass)
    selected: list[dict[str, Any]] = []
    overflow: list[dict[str, Any]] = []
    for rec in candidates:
        cat_key = rec["category"].lower()
        if category_counts[cat_key] < 6 and len(selected) < TARGET_COUNT:
            category_counts[cat_key] += 1
            selected.append(rec)
        else:
            overflow.append(rec)

    for rec in overflow:
        if len(selected) >= TARGET_COUNT:
            break
        category_counts[rec["category"].lower()] += 1
        selected.append(rec)

    catalog_records: list[dict[str, Any]] = []
    for idx, rec in enumerate(selected, start=1):
        catalog_records.append(
            {
                "medicine_code": f"DEMO-MED-{idx:04d}",
                **rec,
            }
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    catalog_path = OUTPUT_DIR / "medicines_catalog.json"
    meta_path = OUTPUT_DIR / "transformation_metadata.json"

    catalog_path.write_text(
        json.dumps(catalog_records, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    metadata = {
        "dataset_id": DATASET_ID,
        "dataset_name": "PharmaLens Indian Medicine Catalog",
        "dataset_url": DATASET_URL,
        "license": DATASET_LICENSE,
        "extracted_at_utc": datetime.now(UTC).isoformat(),
        "total_source_dataset_rows": total_source_rows,
        "sampled_source_rows": len(raw_rows),
        "valid_unique_candidates": len(candidates),
        "selected_medicine_count": len(catalog_records),
        "distinct_categories_selected": len({r["category"] for r in catalog_records}),
        "distinct_manufacturers_selected": len({r["manufacturer"] for r in catalog_records}),
        "unit_distribution": dict(Counter(r["unit_of_measurement"] for r in catalog_records)),
        "rejections": dict(rejection_counts),
        "field_mapping": {
            "product_name": "Medicine.name (whitespace normalized, <= 200 chars)",
            "salt_composition": "Medicine.generic_name (whitespace normalized, <= 200 chars)",
            "manufacturer": "Medicine.manufacturer (whitespace normalized, <= 150 chars)",
            "category": "Medicine.category (whitespace normalized, <= 100 chars)",
            "price": (
                "Reference mrp_inr used for purchase unit_cost / sale unit_price / "
                "Batch.selling_price"
            ),
        },
        "unsupported_source_fields_excluded": [
            "description",
            "side_effects",
            "drug_interactions",
            "layer1_reviews",
        ],
    }
    meta_path.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
