
from pathlib import Path
from difflib import SequenceMatcher
import re
import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"

st.set_page_config(page_title="PRICEWISE", page_icon="🛍️", layout="wide")


# HELPERS
def clean(x):
    return re.sub(r"[^a-z0-9]+", " ", str(x).lower()).strip()


def to_mnt(price, currency, rate):
    if pd.isna(price):
        return None
    if currency in ["MNT", "₮"]:
        return float(price)
    if currency == "USD":
        return float(price) * rate
    return None


def product_key(r):
    gtin = str(r.get("gtin", "")).strip()
    brand = str(r.get("brand", "")).strip()
    model = str(r.get("model", "")).strip()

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

    df = pd.read_csv(path, compression="gzip", low_memory=False)

    if df.empty or "title" not in df:
        raise ValueError("Invalid product catalogue.")

    for col in [
        "brand", "model", "gtin", "category", "search_title",
        "image_url", "url", "original_price"
    ]:
        if col not in df:
            df[col] = ""

    if "price" not in df:
        raise ValueError("Catalogue has no price column.")

    if "currency" not in df:
        df["currency"] = "USD"
    if "retailer" not in df:
        df["retailer"] = "Unknown"

    for col in ["price", "original_price"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown").astype(str)
    df["currency"] = df["currency"].fillna("USD").astype(str).str.upper()

    df = df[df["price"] > 0].copy()
    df["group"] = df.apply(product_key, axis=1)
    return df


# LOAD UNEGUI
@st.cache_data
def load_unegui():
    path = DATA / "unegui.csv"

    if not path.exists():
        return pd.DataFrame(columns=["title", "price_mnt"])

    d = pd.read_csv(path, low_memory=False)

    if "price_mnt" not in d:
        d["price_mnt"] = d["price"] if "price" in d else None
    if "title" not in d:
        return pd.DataFrame(columns=["title", "price_mnt"])

    d["title"] = d["title"].fillna("").astype(str)
    d["price_mnt"] = pd.to_numeric(d["price_mnt"], errors="coerce")
    return d[d["price_mnt"] > 0].copy()


# FIND SIMILAR UNEGUI LISTING
def match_unegui(title, local):
    if local.empty:
        return None

    scores = local["title"].apply(
        lambda x: SequenceMatcher(None, clean(title), clean(x)).ratio()
    )
    i = scores.idxmax()
    return local.loc[i] if scores.loc[i] >= 0.90 else None


# LOAD FILES
try:
    df = load_data()
    local = load_unegui()
except Exception as e:
    st.error(f"Unable to load data: {e}")
    st.stop()


# HEADER
st.title("PRICEWISE")
st.caption("Search and compare product prices across stores.")


# SIDEBAR
st.sidebar.header("Search")

query = st.sidebar.text_input("Product name").strip()

stores = sorted(df["retailer"].unique())

selected = st.sidebar.multiselect(
    "Stores", stores, default=stores
)

rate = st.sidebar.number_input(
    "USD to MNT exchange rate",
    min_value=1.0,
    value=3614.09,
    step=1.0
)

if not query:
    st.info("Enter a product name to search.")
    st.stop()


# SEARCH
mask = pd.Series(False, index=df.index)

for col in ["title", "search_title", "category", "brand", "model"]:
    mask |= df[col].fillna("").astype(str).str.contains(
        query, case=False, regex=False
    )

found = df[mask & df["retailer"].isin(selected)].copy()

found["price_mnt"] = found.apply(
    lambda r: to_mnt(r["price"], r["currency"], rate), axis=1
)

found = found.dropna(subset=["price_mnt"])

if found.empty:
    st.warning("No matching products found.")
    st.stop()


# PRICE COMPARISON
st.subheader("Price Comparison")

top = (
    found.sort_values("price_mnt")
    .drop_duplicates("group")
    .head(5)
)

for _, product in top.iterrows():

    title = product["title"]

    # Find similar listings across selected stores
    offers = found.copy()

    offers["similarity"] = offers["title"].apply(
        lambda x: SequenceMatcher(
            None, clean(title), clean(x)
        ).ratio()
    )

    offers = offers[offers["similarity"] >= 0.55]

    # Cheapest listing from each retailer
    offers = (
        offers.sort_values("price_mnt")
        .drop_duplicates("retailer")
        .sort_values("price_mnt")
    )

    if offers.empty:
        continue

    cheapest = float(offers.iloc[0]["price_mnt"])
    unegui_item = match_unegui(title, local)

    with st.container(border=True):

        # IMAGE
        image = product["image_url"]

        if isinstance(image, str) and image.startswith("http"):
            st.image(image, width=150)

        st.markdown(f"### {title}")
        st.markdown(f"**Cheapest price: ₮{cheapest:,.0f}**")

        # ORIGINAL PRICE IN BLUE
        original = product["original_price"]

        if pd.notna(original) and original > 0:
            old_price = to_mnt(
                original, product["currency"], rate
            )

            if old_price:
                st.markdown(
                    f"<span style='color:#3B82F6;font-weight:bold'>"
                    f"Original price: ₮{old_price:,.0f}</span>",
                    unsafe_allow_html=True
                )

        # UNEGUI PRICE IN BLUE
        if unegui_item is not None:
            local_price = float(unegui_item["price_mnt"])

            st.markdown(
                f"<span style='color:#3B82F6;font-weight:bold'>"
                f"Unegui reference: ₮{local_price:,.0f}</span>",
                unsafe_allow_html=True
            )

        # STORE COMPARISON
        st.markdown("**Compare Stores**")

        for _, offer in offers.iterrows():

            price = float(offer["price_mnt"])
            difference = (price - cheapest) / cheapest * 100

            cols = st.columns([2, 5, 2, 2])

            cols[0].write(f"**{offer['retailer']}**")
            cols[1].write(offer["title"])
            cols[2].write(f"₮{price:,.0f}")

            if difference > 0.05:
                cols[3].markdown(
                    f"<span style='color:#dc2626;font-weight:bold'>"
                    f"+{difference:.1f}%</span>",
                    unsafe_allow_html=True
                )
            else:
                cols[3].markdown(
                    "<span style='color:#16a34a;font-weight:bold'>"
                    "Cheapest</span>",
                    unsafe_allow_html=True
                )

            url = offer.get("url")

            if isinstance(url, str) and url.startswith("http"):
                st.caption(
                    f"[View product on {offer['retailer']}]({url})"
                )


# OTHER LISTINGS
st.divider()
st.subheader("Other Matching Listings")

for _, item in found.sort_values("price_mnt").head(100).iterrows():

    cols = st.columns([1, 5, 2])
    image = item["image_url"]

    if isinstance(image, str) and image.startswith("http"):
        cols[0].image(image, width=70)

    cols[1].write(f"**{item['title']}**\n\n{item['retailer']}")
    cols[2].write(f"**₮{item['price_mnt']:,.0f}**")
