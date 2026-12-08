from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

DATA = Path(__file__).parent / "data"
st.set_page_config(page_title="PRICEWISE", page_icon="🛍️", layout="wide")


def clean_code(value):
    text = str(value).strip().removesuffix(".0")
    return "" if text.lower() in ("", "nan", "none") else text


@st.cache_data
def load_catalog():
    file_path = DATA / "catalog.csv.gz"
    df = pd.read_csv(file_path, dtype={"gtin": str})

    for column in ["category", "market_type", "image_url", "gtin", "original_price"]:
        if column not in df.columns:
            df[column] = None

    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(df["original_price"], errors="coerce")
    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown")
    df["currency"] = df["currency"].fillna("USD")
    df["gtin"] = df["gtin"].map(clean_code)

    if df["market_type"].notna().any():
        df = df[df["market_type"] == "retail"]

    return df[df["price"].notna() & (df["price"] > 0)].reset_index(drop=True)


@st.cache_data
def load_unegui():
    file_path = DATA / "unegui.csv"
    df = pd.read_csv(file_path)
    df["price_mnt"] = pd.to_numeric(df["price_mnt"], errors="coerce")
    df["title"] = df["title"].fillna("").astype(str)
    return df[df["price_mnt"].notna() & (df["price_mnt"] > 0)].copy()


def find_store_matches(chosen, products):
    other_products = products[
        (products["retailer"] != chosen["retailer"])
        & (products["currency"] == chosen["currency"])
    ]

    matches = []
    chosen_title = chosen["title"].lower()
    for index, item in other_products.iterrows():
        if chosen["gtin"] and item["gtin"] == chosen["gtin"]:
            matches.append((1.0, index))
            continue

        score = SequenceMatcher(None, chosen_title, item["title"].lower()).ratio()
        if score >= 0.88:
            matches.append((score, index))

    if not matches:
        return products.iloc[0:0]

    matches.sort(reverse=True)
    matched_rows = other_products.loc[[index for score, index in matches]]
    return matched_rows.drop_duplicates("retailer")


def find_unegui_matches(chosen, listings):
    """Only return very close title matches; never invent a local price."""
    chosen_title = str(chosen["title"]).lower().strip()
    matches = []

    for index, title in zip(listings.index, listings["title"]):
        score = SequenceMatcher(None, chosen_title, title.lower().strip()).ratio()
        if score >= 0.88:
            matches.append((score, index))

    matches.sort(reverse=True)
    return listings.loc[[index for score, index in matches]] if matches else listings.iloc[0:0]


def add_discount_label(frame):
    frame = frame.copy()
    frame["Discount"] = ""
    valid = (
        frame["original_price"].notna()
        & frame["price"].notna()
        & (frame["original_price"] > frame["price"])
    )
    frame.loc[valid, "Discount"] = (
        ((frame.loc[valid, "original_price"] - frame.loc[valid, "price"])
         / frame.loc[valid, "original_price"] * 100)
        .round()
        .astype(int)
        .astype(str)
        + "% OFF"
    )
    return frame


st.title("🛍️ PRICEWISE")
st.caption("Search products and compare listed prices across stores. Dataset prices are snapshots, not live quotes.")

catalog_file = DATA / "catalog.csv.gz"
if not catalog_file.exists():
    st.error("The product dataset is missing. Put catalog.csv.gz inside the data folder.")
    st.stop()

products = load_catalog()

st.sidebar.header("Find a product")
search_word = st.sidebar.text_input("Product name or category", "headphones").strip()
all_stores = sorted(products["retailer"].unique())
selected_stores = st.sidebar.multiselect("Stores", all_stores, default=all_stores)
exchange_rate = st.sidebar.number_input(
    "MNT per 1 USD", min_value=1.0, value=3614.09, step=1.0,
    help="Update this reference rate before making a real purchase decision."
)

store_products = products[products["retailer"].isin(selected_stores)]
results = store_products[
    store_products["title"].str.contains(search_word, case=False, regex=False, na=False)
    | store_products["category"].fillna("").astype(str).str.contains(
        search_word, case=False, regex=False, na=False
    )
].copy()

if results.empty:
    st.warning("No products found. Try another search word or select more stores.")
    st.stop()

if results["price"].nunique() > 1:
    min_price = float(results["price"].min())
    max_price = float(results["price"].max())
    price_range = st.sidebar.slider("Price range", min_price, max_price, (min_price, max_price))
    results = results[results["price"].between(*price_range)]

if results.empty:
    st.warning("No products are in that price range.")
    st.stop()

labels = results["title"].str.slice(0, 85) + " — " + results["retailer"]
selected_index = st.sidebar.selectbox(
    "Choose a product to compare", results.index.tolist(),
    format_func=lambda index: labels.loc[index]
)
chosen = results.loc[selected_index]

# The Mongolia section is created only when a close title match with a real price exists.
unegui_file = DATA / "unegui.csv"
local_matches = pd.DataFrame()
if unegui_file.exists() and chosen["currency"] == "USD":
    local_listings = load_unegui()
    local_matches = find_unegui_matches(chosen, local_listings)

if local_matches.empty:
    overview_tab, compare_tab = st.tabs(["Overview", "Compare stores"])
    mongolia_tab = None
else:
    overview_tab, compare_tab, mongolia_tab = st.tabs(
        ["Overview", "Compare stores", "Mongolian price"]
    )

with overview_tab:
    first, second, third = st.columns(3)
    first.metric("Matching listings", f"{len(results):,}")
    second.metric("Median listed price", f"{results['price'].median():,.2f} {chosen['currency']}")
    third.metric("Lowest listed price", f"{results['price'].min():,.2f} {chosen['currency']}")

    st.plotly_chart(
        px.histogram(results, x="price", color="retailer", title="Price distribution"),
        use_container_width=True
    )

    display_table = add_discount_label(results)
    columns = ["retailer", "title", "price", "currency", "Discount"]
    st.dataframe(display_table[columns], hide_index=True, use_container_width=True)
    st.download_button(
        "Download search results",
        display_table[columns].to_csv(index=False).encode("utf-8-sig"),
        file_name="pricewise_search_results.csv",
        mime="text/csv"
    )

with compare_tab:
    st.subheader(chosen["title"])
    if isinstance(chosen.get("image_url"), str) and chosen["image_url"].startswith("http"):
        st.image(chosen["image_url"], width=250)

    original_price = chosen["original_price"]
    if pd.notna(original_price) and original_price > chosen["price"]:
        discount = (original_price - chosen["price"]) / original_price * 100
        st.success(f"{discount:.0f}% OFF at {chosen['retailer']}")

    store_matches = find_store_matches(chosen, store_products)
    comparison = pd.concat([chosen.to_frame().T, store_matches])
    comparison = comparison[["retailer", "title", "price", "currency"]].copy()
    comparison["price"] = pd.to_numeric(comparison["price"], errors="coerce")
    comparison = comparison.sort_values("price")
    cheapest = comparison["price"].min()
    comparison["Difference from cheapest"] = comparison["price"] - cheapest

    if len(comparison) > 1:
        st.plotly_chart(
            px.bar(comparison, x="retailer", y="price", title="Similar listings across stores"),
            use_container_width=True
        )
        st.caption("Listings are matched by product code or very similar titles. Check the exact model and specifications before buying.")
    else:
        st.write("No close match was found in another store.")

    st.dataframe(
        comparison.style.format({
            "price": "{:,.2f}",
            "Difference from cheapest": "{:,.2f}"
        }).map(
            lambda value: "font-weight: bold; color: green" if value == cheapest else "text-decoration: line-through",
            subset=["price"]
        ),
        hide_index=True,
        use_container_width=True
    )

if mongolia_tab is not None:
    with mongolia_tab:
        st.subheader("Compare with a Mongolian listing")
        st.caption("Only close title matches with a listed Unegui price are shown.")
        chosen_local_index = st.selectbox(
            "Matching Unegui listing", local_matches.index.tolist(),
            format_func=lambda index: (
                f"{local_matches.at[index, 'title']} — "
                f"{local_matches.at[index, 'price_mnt']:,.0f} ₮"
            )
        )
        local_price = float(local_matches.at[chosen_local_index, "price_mnt"])
        international_price_mnt = float(chosen["price"]) * exchange_rate
        difference_percent = (local_price - international_price_mnt) / international_price_mnt * 100

        left, right = st.columns(2)
        left.metric("International listing converted to MNT", f"{international_price_mnt:,.0f} ₮")
        right.metric("Mongolian listing", f"{local_price:,.0f} ₮", f"{difference_percent:+.1f}%")
        listing_url = local_matches.at[chosen_local_index, "url"]
        if isinstance(listing_url, str) and listing_url.startswith("http"):
            st.link_button("Open Unegui listing", listing_url)
        st.caption("Unegui asking prices may be for used items. Exchange rates, shipping, taxes and item condition can affect the comparison.")
