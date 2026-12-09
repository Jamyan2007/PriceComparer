
from pathlib import Path
from difflib import SequenceMatcher
import re
import pandas as pd
import streamlit as st


# SETTINGS
DATA = Path(__file__).parent / "data"
MAX_PER_STORE = 2
MAX_PRODUCTS = 5
MATCH_THRESHOLD = 0.55
UNEGUI_THRESHOLD = 0.65

st.set_page_config(
    page_title="PRICEWISE",
    page_icon="🛍️",
    layout="wide"
)


# HELPERS
def clean(value):
    return re.sub(
        r"[^a-z0-9]+", " ", str(value).lower()
    ).strip()


def to_mnt(price, currency, rate):
    if pd.isna(price):
        return None

    currency = str(currency).upper()

    if currency == "USD":
        return float(price) * rate

    if currency in ["MNT", "₮"]:
        return float(price)

    return None


def product_key(row):
    gtin = str(row.get("gtin", "")).strip()
    model = str(row.get("model", "")).strip()
    brand = str(row.get("brand", "")).strip()

    if gtin and gtin.lower() not in ["nan", "none"]:
        return "gtin:" + gtin

    if model and model.lower() not in ["nan", "none"]:
        return f"model:{brand}|{model}"

    title = row.get("search_title", "")

    if pd.isna(title) or not str(title).strip():
        title = row["title"]

    return "title:" + clean(title)


def similarity(a, b):
    return SequenceMatcher(None, a, b).ratio()


# LOAD INTERNATIONAL CATALOGUE
@st.cache_data
def load_data():
    path = DATA / "catalog.csv.gz"

    if not path.exists() or path.stat().st_size < 1000:
        raise ValueError("catalog.csv.gz is missing or empty.")

    df = pd.read_csv(
        path,
        compression="gzip",
        low_memory=False
    )

    if df.empty or "title" not in df or "price" not in df:
        raise ValueError("Invalid product catalogue.")

    defaults = {
        "brand": "",
        "model": "",
        "gtin": "",
        "category": "",
        "search_title": "",
        "image_url": "",
        "url": "",
        "original_price": None,
        "currency": "USD",
        "retailer": "Unknown"
    }

    for col, default in defaults.items():
        if col not in df:
            df[col] = default

    for col in ["price", "original_price"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    text_columns = [
        "title", "brand", "model", "gtin",
        "search_title", "category", "image_url",
        "url", "retailer", "currency"
    ]

    for col in text_columns:
        df[col] = df[col].fillna("").astype(str)

    df["currency"] = df["currency"].replace("", "USD").str.upper()
    df["retailer"] = df["retailer"].replace("", "Unknown")

    df = df[df["price"] > 0].copy()

    df["group"] = df.apply(product_key, axis=1)
    df["clean_title"] = df["title"].map(clean)

    return df


# LOAD UNEGUI
@st.cache_data
def load_unegui():
    path = DATA / "unegui.csv"

    if not path.exists():
        return pd.DataFrame(
            columns=["title", "price_mnt", "clean_title"]
        )

    d = pd.read_csv(path, low_memory=False)

    if "title" not in d:
        return pd.DataFrame(
            columns=["title", "price_mnt", "clean_title"]
        )

    if "price_mnt" not in d:
        d["price_mnt"] = d["price"] if "price" in d else None

    d["title"] = d["title"].fillna("").astype(str)
    d["price_mnt"] = pd.to_numeric(
        d["price_mnt"], errors="coerce"
    )

    d = d[d["price_mnt"] > 0].copy()
    d["clean_title"] = d["title"].map(clean)

    return d


# MATCH UNEGUI
def match_unegui(title, local):
    if local.empty:
        return None

    target = clean(title)

    scores = local["clean_title"].map(
        lambda value: similarity(target, value)
    )

    idx = scores.idxmax()

    if scores.loc[idx] >= UNEGUI_THRESHOLD:
        return local.loc[idx]

    return None


# FIND SIMILAR STORE LISTINGS
def find_offers(title, found):
    target = clean(title)

    # Calculate similarity only once for each candidate
    scores = found["clean_title"].map(
        lambda value: similarity(target, value)
    )

    similar = found.loc[
        scores >= MATCH_THRESHOLD
    ].copy()

    if similar.empty:
        return similar

    # Remove duplicate listings
    similar = similar.drop_duplicates(
        subset=["retailer", "title", "url"]
    )

    # Cheapest two listings per store
    similar = similar.sort_values("price_mnt")

    offers = (
        similar.groupby("retailer", sort=False)
        .head(MAX_PER_STORE)
        .sort_values("price_mnt")
    )

    return offers


# LOAD DATA
try:
    df = load_data()
    local = load_unegui()

except Exception as e:
    st.error(f"Unable to load product data: {e}")
    st.stop()


# HEADER
st.title("PRICEWISE")
st.caption("Search and compare product prices across stores.")


# SIDEBAR
st.sidebar.header("Search")

query = st.sidebar.text_input("Product name").strip()

stores = sorted(df["retailer"].unique())

selected = st.sidebar.multiselect(
    "Stores",
    stores,
    default=stores
)

rate = st.sidebar.number_input(
    "USD to MNT exchange rate",
    min_value=1.0,
    value=3614.09,
    step=1.0
)


# SEARCH
if not query:
    st.info("Enter a product name to search.")
    st.stop()

mask = pd.Series(False, index=df.index)

for col in [
    "title", "search_title", "category", "brand", "model"
]:
    mask |= df[col].str.contains(
        query,
        case=False,
        regex=False,
        na=False
    )

found = df.loc[
    mask & df["retailer"].isin(selected)
].copy()

found["price_mnt"] = [
    to_mnt(price, currency, rate)
    for price, currency in zip(
        found["price"], found["currency"]
    )
]

found = found.dropna(subset=["price_mnt"])

if found.empty:
    st.warning("No matching products found.")
    st.stop()


# PRICE COMPARISON
st.subheader("Price Comparison")

top = (
    found.sort_values("price_mnt")
    .drop_duplicates("group")
    .head(MAX_PRODUCTS)
)


for _, product in top.iterrows():

    title = product["title"]

    # GET STORE OFFERS
    offers = find_offers(title, found)

    if offers.empty:
        continue

    # FIND UNEGUI REFERENCE
    unegui = match_unegui(title, local)

    # CHOOSE PRICE REFERENCE
    if unegui is not None:

        base = float(unegui["price_mnt"])
        base_label = "Unegui reference price"
        base_description = unegui["title"]

    else:

        cheapest = offers.iloc[0]

        base = float(cheapest["price_mnt"])
        base_label = "Lowest international price"

        base_description = (
            f"{cheapest['retailer']} — {cheapest['title']}"
        )

    # PRODUCT CARD
    with st.container(border=True):

        image_col, info_col = st.columns([1, 3])

        # IMAGE
        with image_col:

            image_url = product["image_url"]

            if image_url.startswith("http"):
                st.image(image_url, width=190)

        # PRODUCT DETAILS
        with info_col:

            st.markdown(f"### {title}")

            st.markdown(
                f"""
                <div style="
                    color:#3B82F6;
                    font-size:27px;
                    font-weight:700;
                ">
                    {base_label}: ₮{base:,.0f}
                </div>
                """,
                unsafe_allow_html=True
            )

            st.caption(base_description)

            # ORIGINAL CATALOGUE PRICE
            original = product["original_price"]

            if pd.notna(original) and original > 0:

                old = to_mnt(
                    original,
                    product["currency"],
                    rate
                )

                if old:
                    st.markdown(
                        f"""
                        <div style="
                            color:#3B82F6;
                            font-size:20px;
                            font-weight:600;
                        ">
                            Original catalogue price: ₮{old:,.0f}
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

        st.divider()

        st.markdown(
            f"**Compare listings across stores** · "
            f"{len(offers)} offers"
        )

        # STORE OFFERS
        for _, offer in offers.iterrows():

            price = float(offer["price_mnt"])

            cols = st.columns([1.5, 4.5, 2, 1.5])

            cols[0].write(f"**{offer['retailer']}**")
            cols[1].write(offer["title"])
            cols[2].markdown(f"**₮{price:,.0f}**")

            # PERCENTAGE AGAINST REFERENCE PRICE
            if base > 0:

                diff = (price - base) / base * 100

                if diff < -0.05:
                    label = f"{diff:.1f}% cheaper"
                    color = "#16a34a"

                elif diff > 0.05:
                    label = f"+{diff:.1f}% more expensive"
                    color = "#dc2626"

                else:
                    label = "0% — Same price"
                    color = "#16a34a"

                cols[2].markdown(
                    f"""
                    <span style="
                        color:{color};
                        font-weight:700;
                    ">
                        {label}
                    </span>
                    """,
                    unsafe_allow_html=True
                )

            # PRODUCT LINK
            url = offer["url"]

            if url.startswith("http"):
                cols[3].markdown(
                    f"[View product]({url})"
                )


# OTHER MATCHING LISTINGS
st.divider()
st.subheader("Other Matching Listings")

other = (
    found.sort_values("price_mnt")
    .head(100)
)

for _, item in other.iterrows():

    cols = st.columns([1, 5, 2])

    if item["image_url"].startswith("http"):
        cols[0].image(item["image_url"], width=70)

    cols[1].write(
        f"**{item['title']}**\n\n{item['retailer']}"
    )

    cols[2].write(
        f"**₮{item['price_mnt']:,.0f}**"
    )
