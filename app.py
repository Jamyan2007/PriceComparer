
from pathlib import Path
from difflib import SequenceMatcher
import re
import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"
st.set_page_config(page_title="PRICEWISE", page_icon="🛍️", layout="wide")


def product_key(r):
    gtin = str(r.get("gtin", "")).strip()
    if gtin and gtin.lower() not in {"nan", "none"}:
        return "gtin:" + gtin

    brand, model = str(r.get("brand", "")).strip(), str(r.get("model", "")).strip()
    if model and model.lower() not in {"nan", "none"}:
        return "model:" + brand.lower() + "|" + model.lower()

    title = r.get("search_title", "")
    if pd.isna(title) or not str(title).strip():
        title = r["title"]
    return "title:" + re.sub(r"[^a-z0-9]+", " ", str(title).lower()).strip()


@st.cache_data
def load_data():
    df = pd.read_csv(DATA / "catalog.csv.gz", compression="gzip", low_memory=False)

    for c in ["brand", "model", "gtin", "category", "search_title",
              "image_url", "url", "original_price"]:
        if c not in df:
            df[c] = ""

    for c in ["price", "original_price"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown").astype(str)
    df["currency"] = df["currency"].fillna("USD").astype(str).str.upper()
    df = df[df["price"].gt(0)].copy()
    df["group"] = df.apply(product_key, axis=1)
    return df


@st.cache_data
def load_unegui():
    p = DATA / "unegui.csv"
    if not p.exists():
        return pd.DataFrame(columns=["title", "price_mnt"])

    d = pd.read_csv(p, low_memory=False)
    if "price_mnt" not in d and "price" in d:
        d["price_mnt"] = d["price"]
    if "price_mnt" not in d:
        return pd.DataFrame(columns=["title", "price_mnt"])

    d["title"] = d["title"].fillna("").astype(str)
    d["price_mnt"] = pd.to_numeric(d["price_mnt"], errors="coerce")
    return d[d["price_mnt"].gt(0)].copy()


def mnt(price, currency, rate):
    if pd.isna(price):
        return None
    if currency in ("MNT", "₮"):
        return float(price)
    if currency == "USD":
        return float(price) * rate
    return None


def unegui_match(title, local):
    if local.empty:
        return None

    clean = lambda x: re.sub(r"[^a-z0-9]+", " ", str(x).lower()).strip()
    scores = local["title"].apply(
        lambda x: SequenceMatcher(None, clean(title), clean(x)).ratio()
    )
    i = scores.idxmax()
    return local.loc[i] if scores.loc[i] >= 0.90 else None


df, local = load_data(), load_unegui()

st.title("🛍️ PRICEWISE")
st.caption("Find products and compare prices across stores.")

# SIDEBAR
st.sidebar.header("Search")
query = st.sidebar.text_input("Product name", "headphones").strip()
stores = sorted(df["retailer"].dropna().unique())
chosen = st.sidebar.multiselect("Stores", stores, default=stores)
rate = st.sidebar.number_input(
    "MNT per 1 USD", min_value=1.0, value=3614.09, step=1.0
)

if not query:
    st.info("Enter a product name to search.")
    st.stop()

# SEARCH
mask = df["title"].str.contains(query, case=False, regex=False, na=False)
for col in ["search_title", "category", "brand", "model"]:
    mask |= df[col].fillna("").astype(str).str.contains(
        query, case=False, regex=False, na=False
    )

found = df[mask & df["retailer"].isin(chosen)].copy()
found["price_mnt"] = found.apply(
    lambda r: mnt(r["price"], r["currency"], rate), axis=1
)
found = found[found["price_mnt"].notna()].copy()

if found.empty:
    st.warning("No matching products found. Try another search or store.")
    st.stop()

# TOP FIVE DISTINCT PRODUCTS
top = (
    found.sort_values("price_mnt")
    .drop_duplicates("group")
    .head(5)
)

st.subheader("⭐ Top 5 matching products")
st.caption("Each product shows its available stores, prices and differences from the cheapest offer.")

for _, product in top.iterrows():
    offers = found[found["group"] == product["group"]].sort_values("price_mnt")
    cheapest = float(offers.iloc[0]["price_mnt"])
    local_item = unegui_match(product["title"], local)

    with st.container(border=True):
        image = product.get("image_url")
        if isinstance(image, str) and image.startswith(("http://", "https://")):
            st.image(image, width=180)

        st.markdown(f"### {product['title']}")
        st.markdown(f"**Cheapest available price: ₮{cheapest:,.0f}**")

        # UNEGUI REFERENCE
        if local_item is not None:
            local_price = float(local_item["price_mnt"])
            st.write(f"**Unegui:** ₮{local_price:,.0f} — {local_item['title']}")

            diff = (cheapest - local_price) / local_price * 100
            if diff < -0.05:
                st.markdown(
                    f"<span style='color:#16a34a;font-weight:700'>"
                    f"Cheapest store is {abs(diff):.1f}% cheaper than Unegui</span>",
                    unsafe_allow_html=True
                )
            elif diff > 0.05:
                st.markdown(
                    f"<span style='color:#dc2626;font-weight:700'>"
                    f"Cheapest store is +{diff:.1f}% more expensive than Unegui</span>",
                    unsafe_allow_html=True
                )
            else:
                st.write("Cheapest store and Unegui have the same price.")

        # STORE-BY-STORE COMPARISON
        st.markdown("**Compare stores**")

        for _, offer in offers.iterrows():
            price = float(offer["price_mnt"])
            diff = (price - cheapest) / cheapest * 100

            cols = st.columns([2, 3, 2, 2])
            cols[0].write(offer["retailer"])
            cols[1].write(offer["title"])
            cols[2].markdown(f"**₮{price:,.0f}**")

            if diff < 0.05:
                cols[3].markdown(
                    "<span style='color:#16a34a;font-weight:700'>Cheapest</span>",
                    unsafe_allow_html=True
                )
            else:
                cols[3].markdown(
                    f"<span style='color:#dc2626;font-weight:700'>+{diff:.1f}%</span>",
                    unsafe_allow_html=True
                )

            url = offer.get("url")
            if isinstance(url, str) and url.startswith("http"):
                st.caption(f"[View on {offer['retailer']}]({url})")

# ADDITIONAL RESULTS
st.divider()
st.subheader("Other matching listings")

for _, item in found.sort_values("price_mnt").head(100).iterrows():
    cols = st.columns([1, 5, 2])
    image = item.get("image_url")

    if isinstance(image, str) and image.startswith(("http://", "https://")):
        cols[0].image(image, width=75)

    cols[1].write(f"**{item['title']}**\n\n{item['retailer']}")
    cols[2].markdown(f"**₮{item['price_mnt']:,.0f}**")
