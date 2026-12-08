from difflib import SequenceMatcher
from pathlib import Path
import re

import pandas as pd
import plotly.express as px
import streamlit as st

# All prices shown in PRICEWISE are converted to Mongolian tugrik (MNT).
# Update this reference rate when you refresh the project data.
USD_TO_MNT = 3614.09
DATA = Path(__file__).parent / "data"

st.set_page_config(page_title="PRICEWISE", page_icon="🛍️", layout="wide")


@st.cache_data
def load_catalog():
    file_path = DATA / "catalog.csv.gz"
    if not file_path.exists():
        return pd.DataFrame()

    df = pd.read_csv(file_path, dtype={"gtin": str})
    required = {
        "title": "", "retailer": "Unknown", "currency": "USD",
        "price": None, "original_price": None, "category": "",
        "image_url": "", "url": "", "gtin": "",
    }
    for column, default in required.items():
        if column not in df.columns:
            df[column] = default

    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown").astype(str)
    df["category"] = df["category"].fillna("").astype(str)
    df["currency"] = df["currency"].fillna("USD").astype(str).str.upper()
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(df["original_price"], errors="coerce")
    df["gtin"] = df["gtin"].fillna("").astype(str).str.replace(r"\.0$", "", regex=True)

    # This project compares retail listings, not wholesale supplier offers.
    if "market_type" in df.columns:
        df = df[df["market_type"].fillna("retail").eq("retail")]

    df = df[df["price"].notna() & (df["price"] > 0)].copy()
    df["price_mnt"] = df.apply(convert_to_mnt, axis=1)
    df["original_price_mnt"] = df.apply(
        lambda row: convert_to_mnt(row, price_column="original_price"), axis=1
    )
    return df[df["price_mnt"].notna()].reset_index(drop=True)


def convert_to_mnt(row, price_column="price"):
    value = row.get(price_column)
    if pd.isna(value) or value <= 0:
        return None
    currency = str(row.get("currency", "USD")).upper()
    if currency == "MNT":
        return float(value)
    if currency == "USD":
        return float(value) * USD_TO_MNT
    return None


@st.cache_data
def load_unegui():
    file_path = DATA / "unegui.csv"
    if not file_path.exists():
        return pd.DataFrame()
    df = pd.read_csv(file_path)
    if "price_mnt" not in df.columns or "title" not in df.columns:
        return pd.DataFrame()
    df["price_mnt"] = pd.to_numeric(df["price_mnt"], errors="coerce")
    df["title"] = df["title"].fillna("").astype(str)
    return df[df["price_mnt"].notna() & (df["price_mnt"] > 0)].copy()


def normalise_title(value):
    value = str(value).lower()
    value = re.sub(r"[^a-z0-9\u0400-\u04ff]+", " ", value)
    return " ".join(value.split())


def similarity(first, second):
    first_clean = normalise_title(first)
    second_clean = normalise_title(second)
    if not first_clean or not second_clean:
        return 0
    sequence_score = SequenceMatcher(None, first_clean, second_clean).ratio()
    first_words = set(first_clean.split())
    second_words = set(second_clean.split())
    word_score = len(first_words & second_words) / max(1, len(first_words | second_words))
    return max(sequence_score, word_score)


def find_store_matches(chosen, catalog):
    candidates = catalog[catalog["retailer"] != chosen["retailer"]].copy()
    if candidates.empty:
        return candidates

    # Prefer the same category to avoid comparing unrelated products.
    chosen_category = str(chosen.get("category", "")).strip()
    if chosen_category:
        same_category = candidates[candidates["category"] == chosen_category]
        if not same_category.empty:
            candidates = same_category.copy()

    chosen_gtin = str(chosen.get("gtin", "")).strip()
    if chosen_gtin:
        exact = candidates[candidates["gtin"].astype(str).str.strip() == chosen_gtin]
        if not exact.empty:
            return exact.sort_values("price_mnt").drop_duplicates("retailer")

    chosen_words = {word for word in normalise_title(chosen["title"]).split() if len(word) > 2}
    if chosen_words:
        # Use a quick text filter before the more expensive similarity check.
        word_pattern = "|".join(re.escape(word) for word in sorted(chosen_words, key=len, reverse=True)[:5])
        candidates = candidates[candidates["title"].str.contains(word_pattern, case=False, regex=True, na=False)].copy()
    candidates["_shared_words"] = candidates["title"].map(
        lambda title: len(chosen_words & set(normalise_title(title).split()))
    )
    candidates = candidates[candidates["_shared_words"] >= 2].copy()
    if candidates.empty:
        return candidates

    candidates["_score"] = candidates["title"].map(
        lambda title: similarity(chosen["title"], title)
    )
    matches = candidates[candidates["_score"] >= 0.72]
    if matches.empty:
        return matches
    return matches.sort_values("_score", ascending=False).drop_duplicates("retailer")


def find_unegui_match(chosen, listings):
    if listings.empty:
        return None

    title = normalise_title(chosen["title"])
    # Avoid comparing toy/model cars with real vehicles listed on Unegui.
    toy_words = {"toy", "remote", "control", "rc", "model", "diecast"}
    if toy_words.intersection(title.split()):
        return None

    words = set(title.split())
    possible = listings[listings["title"].map(
        lambda item: len(words & set(normalise_title(item).split())) >= 2
    )].copy()
    if possible.empty:
        return None

    possible["_score"] = possible["title"].map(
        lambda item: similarity(chosen["title"], item)
    )
    possible = possible[possible["_score"] >= 0.72]
    if possible.empty:
        return None
    return possible.sort_values("_score", ascending=False).iloc[0]


def price_difference_label(price, cheapest):
    if cheapest <= 0:
        return ""
    difference = (price - cheapest) / cheapest * 100
    if abs(difference) < 0.05:
        return "Lowest price"
    if difference > 0:
        return f"{difference:.1f}% more expensive"
    return f"{abs(difference):.1f}% cheaper"


def discount_label(row):
    current = row.get("price_mnt")
    original = row.get("original_price_mnt")
    if pd.isna(current) or pd.isna(original) or original <= 0 or current <= 0:
        return None
    change = (original - current) / original * 100
    if change > 0:
        return f"{change:.0f}% OFF"
    if change < 0:
        return f"{abs(change):.0f}% higher than original price"
    return None


def money(value):
    return f"₮{value:,.0f}"


st.title("🛍️ PRICEWISE")
st.caption("Search a product and compare its prices across international stores and Mongolia. All displayed prices are in MNT.")
st.caption(f"International prices use a reference rate of 1 USD = ₮{USD_TO_MNT:,.2f}. Dataset prices are snapshots, not live quotes.")

catalog_path = DATA / "catalog.csv.gz"
if not catalog_path.exists():
    st.error("The product dataset is missing. Put catalog.csv.gz inside the data folder.")
    st.stop()

products = load_catalog()
if products.empty:
    st.error("The product dataset loaded, but it contains no usable retail prices.")
    st.stop()

# Three searchable filters: no product/store/category dropdown selectors.
product_box, store_box, category_box = st.columns(3)
with product_box:
    product_search = st.text_input("Search product", placeholder="e.g. headphones, Nike shoes")
with store_box:
    store_search = st.text_input("Search store", placeholder="e.g. Amazon, Best Buy")
with category_box:
    category_search = st.text_input("Search category", placeholder="e.g. electronics, clothing")

results = products.copy()
if product_search.strip():
    results = results[results["title"].str.contains(product_search.strip(), case=False, regex=False, na=False)]
if store_search.strip():
    results = results[results["retailer"].str.contains(store_search.strip(), case=False, regex=False, na=False)]
if category_search.strip():
    results = results[results["category"].str.contains(category_search.strip(), case=False, regex=False, na=False)]

if not product_search.strip() and not store_search.strip() and not category_search.strip():
    st.info("Enter a product name, store or category above to start comparing prices.")
    st.stop()
if results.empty:
    st.warning("No products found. Try a different search.")
    st.stop()

st.subheader(f"Search results · {len(results):,} listings")
st.caption("Each result shows its closest available store matches. Percentage differences are measured against the cheapest matched listing.")

unegui_listings = load_unegui()
# Limit the visible results so the page stays quick and easy to browse.
results = results.drop_duplicates(subset=["retailer", "title", "price_mnt"]).head(20)

for _, chosen in results.iterrows():
    store_matches = find_store_matches(chosen, products)
    comparison = pd.concat([chosen.to_frame().T, store_matches], ignore_index=True)
    comparison = comparison.drop_duplicates(subset=["retailer"]).copy()
    comparison["price_mnt"] = pd.to_numeric(comparison["price_mnt"], errors="coerce")
    comparison = comparison.dropna(subset=["price_mnt"]).sort_values("price_mnt")
    cheapest = float(comparison["price_mnt"].min()) if not comparison.empty else float(chosen["price_mnt"])

    with st.container(border=True):
        image_col, info_col = st.columns([1, 4])
        with image_col:
            image_url = chosen.get("image_url", "")
            if isinstance(image_url, str) and image_url.startswith("http"):
                st.image(image_url, use_container_width=True)
            else:
                st.markdown("<div style='font-size:48px;text-align:center;padding:25px'>🛍️</div>", unsafe_allow_html=True)
        with info_col:
            st.markdown(f"**{chosen['title']}**")
            st.caption(str(chosen["retailer"]))
            st.markdown(f"### {money(float(chosen['price_mnt']))}")
            label = discount_label(chosen)
            if label:
                st.success(label)
            product_url = chosen.get("url", "")
            if isinstance(product_url, str) and product_url.startswith("http"):
                st.link_button("View store listing", product_url)

        if len(comparison) > 1:
            table = comparison[["retailer", "title", "price_mnt"]].copy()
            table["Price difference"] = table["price_mnt"].map(
                lambda value: price_difference_label(float(value), cheapest)
            )
            table = table.rename(columns={
                "retailer": "Store", "title": "Product", "price_mnt": "Price (MNT)"
            })
            table["Price (MNT)"] = table["Price (MNT)"].map(money)
            st.dataframe(table, hide_index=True, use_container_width=True)
        else:
            st.caption("No sufficiently similar listing was found at another store.")

        local_match = find_unegui_match(chosen, unegui_listings)
        if local_match is not None:
            international_price = float(chosen["price_mnt"])
            local_price = float(local_match["price_mnt"])
            local_difference = (local_price - international_price) / international_price * 100
            if local_difference > 0.05:
                local_label = f"{local_difference:.1f}% more expensive than the international listing"
            elif local_difference < -0.05:
                local_label = f"{abs(local_difference):.1f}% cheaper than the international listing"
            else:
                local_label = "About the same price"

            st.markdown("**Mongolian price comparison · Unegui**")
            local_col, difference_col = st.columns(2)
            local_col.metric("Unegui price", money(local_price))
            difference_col.metric("Compared with this store", local_label)
            local_url = local_match.get("url", "")
            if isinstance(local_url, str) and local_url.startswith("http"):
                st.link_button("View Unegui listing", local_url)

st.divider()
st.caption("Price comparisons are estimates based on product titles, available product codes and the supplied dataset. Confirm the exact model, condition, seller and final price before purchasing.")
