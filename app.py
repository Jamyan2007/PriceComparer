from pathlib import Path
from difflib import SequenceMatcher
import re
import pandas as pd
import streamlit as st


# SETTINGS
DATA = Path(__file__).parent / "data"

st.set_page_config(
    page_title="PRICEWISE",
    page_icon="🛍️",
    layout="wide"
)


# HELPERS
def clean(x):
    return re.sub(r"[^a-z0-9]+", " ", str(x).lower()).strip()


def to_mnt(price, currency, rate):
    if pd.isna(price):
        return None

    if currency == "USD":
        return float(price) * rate

    if currency in ["MNT", "₮"]:
        return float(price)

    return None


def product_key(r):
    gtin = str(r.get("gtin", "")).strip()
    model = str(r.get("model", "")).strip()
    brand = str(r.get("brand", "")).strip()

    if gtin and gtin.lower() not in ["nan", "none"]:
        return "gtin:" + gtin

    if model and model.lower() not in ["nan", "none"]:
        return f"model:{brand}|{model}"

    title = r.get("search_title", "")

    if pd.isna(title) or not str(title).strip():
        title = r["title"]

    return "title:" + clean(title)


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


# LOAD UNEGUI DATA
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
        if "price" in d:
            d["price_mnt"] = d["price"]
        else:
            d["price_mnt"] = None

    d["title"] = d["title"].fillna("").astype(str)
    d["price_mnt"] = pd.to_numeric(
        d["price_mnt"],
        errors="coerce"
    )

    d = d[d["price_mnt"] > 0].copy()
    d["clean_title"] = d["title"].map(clean)

    return d


# MATCH UNEGUI PRODUCTS
def match_unegui(title, local):
    if local.empty:
        return None

    target = clean(title)

    scores = local["clean_title"].map(
        lambda x: SequenceMatcher(
            None,
            target,
            x
        ).ratio()
    )

    idx = scores.idxmax()

    # More flexible matching than the previous 0.90 threshold
    if scores[idx] >= 0.65:
        return local.loc[idx]

    return None


# LOAD FILES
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

query = st.sidebar.text_input(
    "Product name"
).strip()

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


# REQUIRE SEARCH
if not query:
    st.info("Enter a product name to search.")
    st.stop()


# SEARCH PRODUCTS
mask = pd.Series(False, index=df.index)

for col in [
    "title",
    "search_title",
    "category",
    "brand",
    "model"
]:
    mask |= df[col].str.contains(
        query,
        case=False,
        regex=False,
        na=False
    )

found = df[
    mask & df["retailer"].isin(selected)
].copy()

found["price_mnt"] = [
    to_mnt(price, currency, rate)
    for price, currency in zip(
        found["price"],
        found["currency"]
    )
]

found = found.dropna(subset=["price_mnt"])

if found.empty:
    st.warning("No matching products found.")
    st.stop()


# PRICE COMPARISON
st.subheader("Price Comparison")

top = (
    found
    .sort_values("price_mnt")
    .drop_duplicates("group")
    .head(5)
)


for _, product in top.iterrows():

    title = product["title"]
    target = clean(title)

    # FIND SIMILAR PRODUCTS
    offers = found[
        found["clean_title"].map(
            lambda x: SequenceMatcher(
                None,
                target,
                x
            ).ratio() >= 0.55
        )
    ]

    offers = (
        offers
        .sort_values("price_mnt")
        .drop_duplicates("retailer")
        .head(5)
    )

    if offers.empty:
        continue

    # FIND UNEGUI PRICE
    unegui = match_unegui(title, local)

    with st.container(border=True):

        image_col, info_col = st.columns([1, 3])

        # PRODUCT IMAGE
        with image_col:

            image = product["image_url"]

            if image.startswith("http"):
                st.image(image, width=190)

        # PRODUCT INFORMATION
        with info_col:

            st.markdown(f"### {title}")

            if unegui is not None:

                base = float(unegui["price_mnt"])

                st.markdown(
                    f"""
                    <div style="
                        color:#3B82F6;
                        font-size:27px;
                        font-weight:700;
                    ">
                        Unegui: ₮{base:,.0f}
                    </div>
                    """,
                    unsafe_allow_html=True
                )

                st.caption(unegui["title"])

            else:
                base = None

                st.info(
                    "No reliable Unegui price match found."
                )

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
            "**Compare similar products across stores**"
        )

        # STORE OFFERS
        for _, offer in offers.iterrows():

            price = float(offer["price_mnt"])

            cols = st.columns([1.5, 4.5, 2, 1.5])

            cols[0].write(
                f"**{offer['retailer']}**"
            )

            cols[1].write(
                offer["title"]
            )

            cols[2].markdown(
                f"**₮{price:,.0f}**"
            )

            # PRICE DIFFERENCE AGAINST UNEGUI
            if base is not None and base > 0:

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

for _, item in (
    found
    .sort_values("price_mnt")
    .head(100)
    .iterrows()
):

    cols = st.columns([1, 5, 2])

    if item["image_url"].startswith("http"):
        cols[0].image(
            item["image_url"],
            width=70
        )

    cols[1].write(
        f"**{item['title']}**\n\n{item['retailer']}"
    )

    cols[2].write(
        f"**₮{item['price_mnt']:,.0f}**"
    )
