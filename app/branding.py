import json, os

BRAND_FILE = os.path.join("instance", "brand_config.json")

DEFAULT_BRAND = {
    # Identity & Visuals
    "company_name": "MOLOGIX WMS",
    "industry_type": "General & Multi-Trade Warehouse",
    "tagline": "Real-Time Warehouse Operations & Live Inventory Analytics",
    "primary_color": "#ea580c",
    "secondary_color": "#0f172a",
    "logo_icon": "bi-box-seam-fill",
    "logo_bg": "linear-gradient(135deg, #ea580c, #0f172a)",
    "custom_logo_url": "",

    # Inventory & Packaging Terminology
    "item_term": "Catalog SKUs",
    "unit_label": "Units",
    "bulk_unit_label": "Cartons / Drums",
    "batch_term": "Batch / Lot #",

    # Warehouse Structure Terminology
    "facility_term": "Warehouses",
    "zone_term": "Storage Zones",
    "bin_term": "Bins / Racks",

    # Trading Parties & Operations
    "client_term": "Customer / Dealer",
    "supplier_term": "Supplier / Vendor",
    "inbound_term": "Inbound (PO/GRN)",
    "outbound_term": "Outbound Dispatch",

    # Fleet & Logistics Terminology
    "vehicle_term": "Delivery Vehicle",
    "pod_term": "Proof of Delivery (POD)",

    # Currency, Tax & Accounting (Khata)
    "currency_symbol": "Rs.",
    "ledger_term": "Khata & Ledger",
    "tax_label": "Tax NTN / STRN",
    "support_phone": "+92-300-0000000",
    "receipt_footer": "Thank you for your business!"
}

def get_brand():
    merged = dict(DEFAULT_BRAND)
    if os.path.exists(BRAND_FILE):
        try:
            with open(BRAND_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                for k, v in data.items():
                    if isinstance(v, str) and (v.strip() or k == "custom_logo_url"):
                        merged[k] = v.strip()
        except Exception:
            pass
    p = merged.get("primary_color", "#ea580c")
    s = merged.get("secondary_color", "#0f172a")
    merged["logo_bg"] = f"linear-gradient(135deg, {p}, {s})"
    return merged

def save_brand(data):
    os.makedirs("instance", exist_ok=True)
    current = get_brand()
    for k in DEFAULT_BRAND.keys():
        if k in data and isinstance(data[k], str):
            val = data[k].strip()
            if val or k == "custom_logo_url":
                current[k] = val
    p = current.get("primary_color", "#ea580c")
    s = current.get("secondary_color", "#0f172a")
    current["logo_bg"] = f"linear-gradient(135deg, {p}, {s})"
    with open(BRAND_FILE, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2)
    return current
