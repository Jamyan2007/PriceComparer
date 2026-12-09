
from difflib import SequenceMatcher
from pathlib import Path
import re

import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"

st.set_page_config(page_title="PRICEWISE", page_icon="🛍️", layout="wide")


@st.cache_data
def load_catalog():
    path = DATA / "catalog.csv.gz"
    df = pd.read_csv(
        path,
        compression="gzip",
        dtype={"gtin": str},
        low_memory=False
    )

    for column in [
        "category", "image_url", "gtin",
        "original_price", "url", "search_title"
    ]:
        if column not in df.columns:
            df[column] = None

    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown").astype(str)
    df["currency"] = df["currency"].fillna("USD").astype(str).str.upper()
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(
        df["original_price"], errors="coerce"
    )
    df["gtin"] = (
        df["gtin"].fillna("").astype(str)
        .str.replace(r"\.0$", "", regex=True)
    )

    if "market_type" in df.columns and df["market_type"].notna().any():
        df = df[
            df["market_type"].astype(str).str.lower().eq("retail")
        ]

    return df[df["price"].notna() & (df["price"] > 0)].copy()


@st.cache_data
def load_unegui():
    path = DATA / "unegui.csv"

    if not path.exists():
        return pd.DataFrame(
            columns=["title", "price_mnt", "url"]
        )

    df = pd.read_csv(path, low_memory=False)

    if "price_mnt" not in df.columns and "price" in df.columns:
        df["price_mnt"] = df["price"]

    if "url" not in df.columns:
        df["url"] = ""

    df["title"] = df["title"].fillna("").astype(str)
    df["price_mnt"] = pd.to_numeric(
        df["price_mnt"], errors="coerce"
    )

    return df[
        df["price_mnt"].notna() & (df["price_mnt"] > 0)
    ].copy()


def to_mnt(price, currency, usd_rate):
    if pd.isna(price):
        return None

    currency = str(currency).upper()

    if currency in ["MNT", "MNT.", "₮"]:
        return float(price)

    if currency == "USD":
        return float(price) * usd_rate

    return None


def clean_text(value):
    value = str(value).lower()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def search_unegui(listings, query):
    if listings.empty:
        return listings

    query_clean = clean_text(query)

    if not query_clean:
        return listings.iloc[0:0]

    vehicle_words = {
        "car", "cars", "vehicle", "vehicles",
        "auto", "automobile"
    }

    if query_clean in vehicle_words:
        return listings

    words = [
        word for word in query_clean.split()
        if len(word) > 1
    ]

    mask = listings["title"].str.contains(
        query,
        case=False,
        regex=False,
        na=False
    )

    if not mask.any() and words:
        mask = listings["title"].apply(
            lambda title: any(
                word in clean_text(title).split()
                for word in words
            )
        )

    return listings[mask].copy()


def product_group_key(row):
    gtin = str(row.get("gtin", "")).strip()

    if gtin and gtin.lower() not in {"nan", "none"}:
        return "gtin:" + gtin

    return "title:" + clean_text(row.get("title", ""))


def closest_unegui_match(title, local_listings):
    if local_listings.empty:
        return None, 0

    clean_title = clean_text(title)
    best_index = None
    best_score = 0

    for index, local_title in zip(
        local_listings.index,
        local_listings["title"]
    ):
        score = SequenceMatcher(
            None,
            clean_title,
            clean_text(local_title)
        ).ratio()

        if score > best_score:
            best_index = index
            best_score = score

    if best_score >= 0.78:
        return best_index, best_score

    return None, best_score


st.title("🛍️ PRICEWISE")

st.caption(
    "Search products and compare prices across "
    "Mongolian and international listings."
)

catalog_path = DATA / "catalog.csv.gz"

if not catalog_path.exists():
    st.error(
        "The product catalogue is missing. "
        "Put catalog.csv.gz inside the data folder."
    )
    st.stop()

products = load_catalog()
local_listings = load_unegui()


# SIDEBAR

st.sidebar.header("Find a product")

search_word = st.sidebar.text_input(
    "Product name",
    "headphones"
).strip()

all_stores = sorted(
    products["retailer"].dropna().unique().tolist()
)

selected_stores = st.sidebar.multiselect(
    "Stores",
    all_stores,
    default=all_stores
)

exchange_rate = st.sidebar.number_input(
    "MNT per 1 USD",
    min_value=1.0,
    value=3614.09,
    step=1.0
)

if not search_word:
    st.info("Enter a product name to search.")
    st.stop()


# UNEGUI RESULTS FIRST

local_results = search_unegui(
    local_listings,
    search_word
)

if not local_results.empty:
    st.subheader("🇲🇳 Unegui — Mongolia")
    st.caption("Mongolian asking prices")

    for _, item in local_results.sort_values(
        "price_mnt"
    ).head(30).iterrows():

        left, middle, right = st.columns([5, 2, 1])

        left.markdown(f"**{item['title']}**")
        middle.markdown(f"**₮{item['price_mnt']:,.0f}**")

        if (
            isinstance(item.get("url"), str)
            and item["url"].startswith("http")
        ):
            right.link_button("View", item["url"])

    st.divider()


# INTERNATIONAL PRODUCT SEARCH

searchable_title = products["title"].str.contains(
    search_word,
    case=False,
    regex=False,
    na=False
)

if "search_title" in products.columns:
    searchable_title = (
        searchable_title
        | products["search_title"].fillna("").astype(str).str.contains(
            search_word,
            case=False,
            regex=False,
            na=False
        )
    )

if "category" in products.columns:
    searchable_title = (
        searchable_title
        | products["category"].fillna("").astype(str).str.contains(
            search_word,
            case=False,
            regex=False,
            na=False
        )
    )

results = products[
    searchable_title
    & products["retailer"].isin(selected_stores)
].copy()

if results.empty:
    if local_results.empty:
        st.warning(
            "No matching products were found. "
            "Try another search word or select more stores."
        )
    else:
        st.info("No matching international store listings were found.")

    st.stop()


# CONVERT PRICES TO MNT

results["price_mnt"] = results.apply(
    lambda row: to_mnt(
        row["price"],
        row["currency"],
        exchange_rate
    ),
    axis=1
)

results["original_price_mnt"] = results.apply(
    lambda row: to_mnt(
        row["original_price"],
        row["currency"],
        exchange_rate
    ),
    axis=1
)

results = results[
    results["price_mnt"].notna()
].copy()

results["product_group"] = results.apply(
    product_group_key,
    axis=1
)


# MATCH PRODUCTS WITH UNEGUI

local_matches = {}

for group, group_rows in results.groupby("product_group"):

    representative = group_rows.sort_values(
        "price_mnt"
    ).iloc[0]

    local_index, match_score = closest_unegui_match(
        representative["title"],
        local_results
    )

    if local_index is not None:
        local_matches[group] = {
            "index": local_index,
            "score": match_score,
            "price": float(
                local_results.at[local_index, "price_mnt"]
            ),
            "title": str(
                local_results.at[local_index, "title"]
            )
        }


# CALCULATE PRICE DIFFERENCES AGAINST UNEGUI

results["difference_percent"] = None

for index, row in results.iterrows():

    match = local_matches.get(row["product_group"])

    if match:
        results.at[index, "difference_percent"] = (
            (
                float(row["price_mnt"]) - match["price"]
            ) / match["price"]
        ) * 100

results = results.sort_values(
    "price_mnt"
).reset_index(drop=True)


# TOP 5 SIMILAR PRODUCTS

st.subheader("⭐ Top 5 Similar Products")

st.caption(
    "Each product is represented by its cheapest available "
    "store offer. Price differences are compared with Unegui "
    "when a reliable matching listing is available."
)

top_products = (
    results.sort_values("price_mnt")
    .drop_duplicates("product_group")
    .head(5)
)

if top_products.empty:
    st.info("No similar products were found.")

else:
    for _, item in top_products.iterrows():

        with st.container(border=True):

            image_col, details_col, price_col = st.columns(
                [1.2, 4.5, 2]
            )

            image_url = item.get("image_url")

            if (
                isinstance(image_url, str)
                and image_url.startswith(("http://", "https://"))
            ):
                image_col.image(image_url, width=150)
            else:
                image_col.write("No image available")

            details_col.markdown(
                f"**{item['title']}**"
            )

            details_col.write(
                f"Cheapest offer: {item['retailer']}"
            )

            if (
                isinstance(item.get("url"), str)
                and item["url"].startswith("http")
            ):
                details_col.markdown(
                    f"[Open product page]({item['url']})"
                )

            price_col.markdown(
                f"### ₮{item['price_mnt']:,.0f}"
            )

            match = local_matches.get(
                item["product_group"]
            )

            if match:

                difference = (
                    (
                        float(item["price_mnt"]) - match["price"]
                    ) / match["price"]
                ) * 100

                price_col.caption(
                    f"Unegui: ₮{match['price']:,.0f}"
                )

                if difference < -0.05:
                    price_col.markdown(
                        f"<span style='color:#16a34a;"
                        f"font-weight:700'>{difference:.1f}% cheaper</span>",
                        unsafe_allow_html=True
                    )

                elif difference > 0.05:
                    price_col.markdown(
                        f"<span style='color:#dc2626;"
                        f"font-weight:700'>+{difference:.1f}% "
                        f"more expensive</span>",
                        unsafe_allow_html=True
                    )

                else:
                    price_col.markdown(
                        "<span style='font-weight:700'>"
                        "0.0% — same price</span>",
                        unsafe_allow_html=True
                    )

                details_col.caption(
                    f"Compared with Unegui: {match['title']}"
                )

            else:
                price_col.caption(
                    "No reliable matching Unegui listing"
                )


# ALL INTERNATIONAL STORE LISTINGS

st.divider()

st.subheader("🌐 All Matching International Store Listings")

st.caption(
    f"{len(results):,} matching listings · "
    "Sorted from lowest to highest price"
)

for _, item in results.head(100).iterrows():

    with st.container(border=True):

        image_col, details_col, price_col = st.columns(
            [1.2, 4.5, 2]
        )

        image_url = item.get("image_url")

        if (
            isinstance(image_url, str)
            and image_url.startswith(("http://", "https://"))
        ):
            image_col.image(image_url, width=150)
        else:
            image_col.write("No image available")

        details_col.markdown(
            f"**{item['title']}**"
        )

        details_col.write(
            str(item["retailer"])
        )

        if (
            isinstance(item.get("url"), str)
            and item["url"].startswith("http")
        ):
            details_col.markdown(
                f"[Open product page]({item['url']})"
            )

        price_col.markdown(
            f"### ₮{item['price_mnt']:,.0f}"
        )

        difference_value = item["difference_percent"]

        if pd.notna(difference_value):

            difference = float(difference_value)

            match = local_matches.get(
                item["product_group"]
            )

            if match:
                price_col.caption(
                    f"Unegui: ₮{match['price']:,.0f}"
                )

            if difference < -0.05:
                price_col.markdown(
                    f"<span style='color:#16a34a;"
                    f"font-weight:700'>{difference:.1f}% cheaper</span>",
                    unsafe_allow_html=True
                )

            elif difference > 0.05:
                price_col.markdown(
                    f"<span style='color:#dc2626;"
                    f"font-weight:700'>+{difference:.1f}% "
                    f"more expensive</span>",
                    unsafe_allow_html=True
                )

            else:
                price_col.markdown(
                    "<span style='font-weight:700'>"
                    "0.0% — same price</span>",
                    unsafe_allow_html=True
                )


        # SHOW DISCOUNTS ONLY WHEN ORIGINAL PRICE EXISTS

        original_mnt = item.get("original_price_mnt")

        if (
            pd.notna(original_mnt)
            and original_mnt > item["price_mnt"]
        ):
            discount = (
                (original_mnt - item["price_mnt"])
                / original_mnt
            ) * 100

            price_col.caption(
                f"{discount:.0f}% off original price"
            )

        elif (
            pd.notna(original_mnt)
            and original_mnt < item["price_mnt"]
        ):
            increase = (
                (item["price_mnt"] - original_mnt)
                / original_mnt
            ) * 100

            price_col.caption(
                f"{increase:.0f}% above original price"
            )


st.caption(
    "Showing the first 100 matching listings. "
    "Use the store filters to narrow the results."
)
