
from pathlib import Path
from difflib import SequenceMatcher
import re

import pandas as pd
import streamlit as st

# All displayed prices are converted to MNT.
DATA = Path(__file__).parent / "data"

st.set_page_config(
    page_title="PRICEWISE",
    page_icon="🛍️",
    layout="wide"
)


def to_mnt(price, currency, rate):
    if pd.isna(price) or float(price) <= 0:
        return None

    currency = str(currency).upper()

    if currency == "MNT":
        return float(price)

    if currency == "USD":
        return float(price) * rate

    return None


@st.cache_data
def load_catalog():
    path = DATA / "catalog.csv.gz"

    if not path.exists():
        return pd.DataFrame()

    df = pd.read_csv(
        path,
        low_memory=False,
        dtype={"gtin": str}
    )

    needed = {
        "product_id": "",
        "title": "",
        "retailer": "Unknown",
        "currency": "USD",
        "price": None,
        "original_price": None,
        "category": "",
        "image_url": "",
        "url": "",
        "gtin": "",
        "market_type": "retail"
    }

    for col, default in needed.items():
        if col not in df.columns:
            df[col] = default

    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown").astype(str)
    df["currency"] = df["currency"].fillna("USD").astype(str).str.upper()

    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(
        df["original_price"], errors="coerce"
    )

    df["product_id"] = df["product_id"].fillna("").astype(str)

    df = df[
        (df["price"] > 0) &
        (df["market_type"].fillna("retail") == "retail")
    ].copy()

    return df.reset_index(drop=True)


@st.cache_data
def load_unegui():
    path = DATA / "unegui.csv"

    if not path.exists():
        return pd.DataFrame()

    df = pd.read_csv(path, low_memory=False)

    if "title" not in df.columns or "price_mnt" not in df.columns:
        return pd.DataFrame()

    df["title"] = df["title"].fillna("").astype(str)
    df["price_mnt"] = pd.to_numeric(
        df["price_mnt"], errors="coerce"
    )

    return df[df["price_mnt"] > 0].copy()


def clean_title(value):
    value = str(value).lower()
    value = re.sub(
        r"[^a-z0-9\u0400-\u04ff]+",
        " ",
        value
    )
    return " ".join(value.split())


def title_similarity(a, b):
    a_clean = clean_title(a)
    b_clean = clean_title(b)

    if not a_clean or not b_clean:
        return 0

    return SequenceMatcher(
        None,
        a_clean,
        b_clean
    ).ratio()


def price_change_label(price, cheapest):
    if cheapest <= 0:
        return ""

    change = (price - cheapest) / cheapest * 100

    if abs(change) < 0.05:
        return "Cheapest"

    if change > 0:
        return f"{change:.1f}% more expensive"

    return f"{abs(change):.1f}% cheaper"


def original_price_label(current, original):
    if (
        pd.isna(current) or
        pd.isna(original) or
        current <= 0 or
        original <= 0
    ):
        return None

    change = (original - current) / original * 100

    if change > 0:
        return f"{change:.0f}% OFF"

    if change < 0:
        return f"{abs(change):.0f}% above original price"

    return None


def money(value):
    return f"₮{value:,.0f}"


st.title("🛍️ PRICEWISE")

st.caption(
    "Search for a product and compare its prices across stores. "
    "All prices are displayed in Mongolian tugrik (MNT)."
)

products = load_catalog()

if products.empty:
    st.error(
        "Product data is missing or has no usable prices. "
        "Put catalog.csv.gz inside the data folder."
    )
    st.stop()


# SEARCH AND SETTINGS ON THE LEFT
st.sidebar.header("Search & settings")

product_search = st.sidebar.text_input(
    "Product name",
    placeholder="e.g. headphones, Toyota Prius"
).strip()

available_stores = sorted(
    products["retailer"].dropna().unique().tolist()
)

selected_stores = st.sidebar.multiselect(
    "Stores",
    available_stores,
    default=available_stores
)

usd_to_mnt = st.sidebar.number_input(
    "MNT per 1 USD",
    min_value=1.0,
    value=3614.09,
    step=10.0,
    help="Change this rate when you want to use a different USD-to-MNT conversion."
)

st.sidebar.caption(
    "Prices are converted to MNT for display."
)

if not selected_stores:
    st.warning("Choose at least one store in the left panel.")
    st.stop()


# FILTER PRODUCTS
filtered = products[
    products["retailer"].isin(selected_stores)
].copy()

if product_search:
    filtered = filtered[
        filtered["title"].str.contains(
            product_search,
            case=False,
            regex=False,
            na=False
        )
    ].copy()

if filtered.empty:
    st.warning(
        "No products found. Try another product name "
        "or select more stores."
    )
    st.stop()


# CONVERT PRICES TO MNT
filtered["price_mnt"] = filtered.apply(
    lambda row: to_mnt(
        row["price"],
        row["currency"],
        usd_to_mnt
    ),
    axis=1
)

filtered["original_price_mnt"] = filtered.apply(
    lambda row: to_mnt(
        row["original_price"],
        row["currency"],
        usd_to_mnt
    ),
    axis=1
)

filtered = filtered.dropna(subset=["price_mnt"]).copy()


# GROUP LISTINGS FOR THE SAME PRODUCT
grouped = []

for product_id, group in filtered.groupby(
    "product_id",
    sort=False
):
    if not product_id:
        continue

    group = group.sort_values("price_mnt")

    grouped.append({
        "product_id": product_id,
        "title": group.iloc[0]["title"],
        "listings": group,
        "lowest_price": float(group["price_mnt"].min())
    })


# FALLBACK IF PRODUCT IDs ARE NOT AVAILABLE
if not grouped and not filtered.empty:

    for _, row in filtered.iterrows():

        grouped.append({
            "product_id": str(row.name),
            "title": row["title"],
            "listings": filtered.loc[[row.name]],
            "lowest_price": float(row["price_mnt"])
        })


# ALWAYS RANK CHEAPEST FIRST
grouped.sort(
    key=lambda item: item["lowest_price"]
)

st.subheader(f"{len(grouped):,} products found")

st.caption(
    "Products are ranked from lowest to highest available price. "
    "Store price differences are measured against the cheapest "
    "listing for the same product."
)


# CLEARLY IDENTIFY THE DEMONSTRATION DATA
if (
    "is_synthetic" in products.columns and
    products["is_synthetic"].fillna(False).astype(bool).all()
):
    st.info(
        "Demo dataset: international store listings and prices "
        "are simulated. They are not live retailer offers "
        "or verified market prices."
    )


unegui = load_unegui()


# LOAD MORE PRODUCTS
if "visible_count" not in st.session_state:
    st.session_state.visible_count = 20

visible = grouped[:st.session_state.visible_count]


# DISPLAY PRODUCT CARDS
for item in visible:

    offers = item["listings"].sort_values("price_mnt")

    cheapest = float(offers["price_mnt"].min())
    first = offers.iloc[0]

    with st.container(border=True):

        image_col, details_col = st.columns([1, 4])

        with image_col:

            image_url = first.get("image_url", "")

            if (
                isinstance(image_url, str) and
                image_url.startswith("http")
            ):
                st.image(image_url, width=180)

            else:
                st.markdown(
                    "<div style='font-size:56px;"
                    "text-align:center;padding:24px'>🛍️</div>",
                    unsafe_allow_html=True
                )

        with details_col:

            st.markdown(f"**{item['title']}**")

            st.markdown(f"### {money(cheapest)}")

            discount = original_price_label(
                first["price_mnt"],
                first["original_price_mnt"]
            )

            if discount:

                if "OFF" in discount:
                    st.success(discount)

                else:
                    st.warning(discount)

            st.caption(
                f"Lowest available price at {first['retailer']}"
            )


        # COMPARE STORES
        st.markdown("**Compare stores**")

        for _, offer in offers.iterrows():

            offer_cols = st.columns([2, 4, 2])

            offer_cols[0].write(str(offer["retailer"]))
            offer_cols[1].write(str(offer["title"]))

            offer_cols[2].markdown(
                f"**{money(float(offer['price_mnt']))}**"
            )

            change = price_change_label(
                float(offer["price_mnt"]),
                cheapest
            )

            if change != "Cheapest":

                st.caption(
                    f"{offer['retailer']}: {change}"
                )

            else:

                st.caption(
                    f"{offer['retailer']}: Cheapest listing"
                )

            offer_discount = original_price_label(
                offer["price_mnt"],
                offer["original_price_mnt"]
            )

            if offer_discount:
                st.caption(
                    f"Store price change: {offer_discount}"
                )

            listing_url = offer.get("url", "")

            if (
                isinstance(listing_url, str) and
                listing_url.startswith("http")
            ):
                st.markdown(
                    f"[View {offer['retailer']} listing]({listing_url})"
                )


        # MONGOLIAN PRICE COMPARISON
        # Show only if a sufficiently similar Unegui listing exists.
        if not unegui.empty:

            scores = unegui["title"].map(
                lambda title: title_similarity(
                    item["title"],
                    title
                )
            )

            best_index = scores.idxmax()
            best_score = float(scores.loc[best_index])

            if best_score >= 0.78:

                local = unegui.loc[best_index]

                local_price = float(local["price_mnt"])

                difference = (
                    (local_price - cheapest) / cheapest * 100
                    if cheapest else 0
                )

                st.markdown(
                    "**Mongolian listing · Unegui**"
                )

                local_cols = st.columns(2)

                local_cols[0].metric(
                    "Unegui asking price",
                    money(local_price)
                )

                if difference > 0.05:
                    label = f"{difference:.1f}% more expensive"

                elif difference < -0.05:
                    label = f"{abs(difference):.1f}% cheaper"

                else:
                    label = "About the same price"

                local_cols[1].metric(
                    "Compared with cheapest store",
                    label
                )

                local_url = local.get("url", "")

                if (
                    isinstance(local_url, str) and
                    local_url.startswith("http")
                ):
                    st.markdown(
                        f"[View Unegui listing]({local_url})"
                    )


# LOAD MORE BUTTON
if st.session_state.visible_count < len(grouped):

    st.write("")

    if st.button("Load 20 more products"):

        st.session_state.visible_count += 20

        st.rerun()


st.divider()

st.caption(
    "The international catalogue is simulated demonstration data. "
    "Confirm the exact model, condition, seller, shipping, taxes "
    "and final price before making a purchase."
)
