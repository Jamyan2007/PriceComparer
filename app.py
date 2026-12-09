
from pathlib import Path
from difflib import SequenceMatcher
import re
import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"

st.set_page_config(page_title="PRICEWISE", page_icon="🛍️", layout="wide")


# LOAD DATA
@st.cache_data
def load_data():
    path = DATA / "catalog.csv.gz"

    if not path.exists() or path.stat().st_size < 1000:
        raise ValueError("Original catalog.csv.gz is missing or empty.")

    df = pd.read_csv(path, compression="gzip", low_memory=False)

    if df.empty or "title" not in df:
        raise ValueError("Invalid product catalogue.")

    for col in ["brand", "model", "gtin", "category", "search_title",
                "image_url", "url", "original_price"]:
        if col not in df:
            df[col] = ""

    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(df["original_price"], errors="coerce")
    df = df[df["price"] > 0].copy()

    df["currency"] = df["currency"].fillna("USD").str.upper()
    df["retailer"] = df["retailer"].fillna("Unknown")
    df["title"] = df["title"].fillna("").astype(str)

    def group(r):
        if pd.notna(r["gtin"]) and str(r["gtin"]).strip():
            return "gtin:" + str(r["gtin"])
        if pd.notna(r["model"]) and str(r["model"]).strip():
            return f"model:{r['brand']}|{r['model']}"
        return "title:" + clean(r["search_title"] or r["title"])

    df["group"] = df.apply(group, axis=1)
    return df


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

    d["price_mnt"] = pd.to_numeric(d["price_mnt"], errors="coerce")
    d["title"] = d["title"].fillna("").astype(str)
    return d[d["price_mnt"] > 0].copy()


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


def match_unegui(title, local):
    if local.empty:
        return None
    scores = local["title"].apply(
        lambda x: SequenceMatcher(None, clean(title), clean(x)).ratio()
    )
    i = scores.idxmax()
    return local.loc[i] if scores[i] >= 0.90 else None


# APP
try:
    df, local = load_data(), load_unegui()
except Exception as e:
    st.error(f"Could not load data: {e}")
    st.stop()

st.title("🛍️ PRICEWISE")
st.caption("Search products and compare prices across stores.")

# SIDEBAR
st.sidebar.header("Search")
query = st.sidebar.text_input("Product name").strip()
stores = sorted(df["retailer"].unique())
selected = st.sidebar.multiselect("Stores", stores, default=stores)
rate = st.sidebar.number_input(
    "USD to MNT exchange rate", min_value=1.0, value=3614.09
)

if not query:
    st.info("Enter a product name to search.")
    st.stop()

# SEARCH
mask = False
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

# TOP 5 PRODUCTS
top = found.sort_values("price_mnt").drop_duplicates("group").head(5)
st.subheader("⭐ Top 5 Matching Products")

for _, product in top.iterrows():
    offers = found[found["group"] == product["group"]].sort_values("price_mnt")
    cheapest = offers.iloc[0]["price_mnt"]
    item = match_unegui(product["title"], local)

    with st.container(border=True):
        image = product["image_url"]
        if isinstance(image, str) and image.startswith("http"):
            st.image(image, width=160)

        st.markdown(f"### {product['title']}")
        st.markdown(f"**Cheapest price: ₮{cheapest:,.0f}**")

        # ORIGINAL PRICE
        original = product["original_price"]
        if pd.notna(original) and original > 0:
            old = to_mnt(original, product["currency"], rate)
            if old and old > 0:
                diff = (old - cheapest) / old * 100
                if abs(diff) > 0.05:
                    color = "#16a34a" if diff > 0 else "#dc2626"
                    label = f"{abs(diff):.1f}% {'off' if diff > 0 else 'above'} original price"
                    st.markdown(
                        f"<span style='color:{color};font-weight:bold'>{label}</span>",
                        unsafe_allow_html=True
                    )

        # UNEGUI
        if item is not None:
            local_price = item["price_mnt"]
            diff = (cheapest - local_price) / local_price * 100
            st.write(f"**Unegui:** {item['title']} — ₮{local_price:,.0f}")

            if abs(diff) <= 0.05:
                st.write("Same price as Unegui.")
            else:
                color = "#16a34a" if diff < 0 else "#dc2626"
                label = "cheaper" if diff < 0 else "more expensive"
                st.markdown(
                    f"<span style='color:{color};font-weight:bold'>"
                    f"Store is {abs(diff):.1f}% {label} than Unegui</span>",
                    unsafe_allow_html=True
                )

        # STORE COMPARISON
        st.markdown("**Compare Stores**")
        for _, offer in offers.iterrows():
            price = offer["price_mnt"]
            diff = (price - cheapest) / cheapest * 100
            cols = st.columns([2, 4, 2, 2])

            cols[0].write(offer["retailer"])
            cols[1].write(offer["title"])
            cols[2].write(f"**₮{price:,.0f}**")

            if diff < 0.05:
                cols[3].markdown(
                    "<span style='color:#16a34a'>Cheapest</span>",
                    unsafe_allow_html=True
                )
            else:
                cols[3].markdown(
                    f"<span style='color:#dc2626'>+{diff:.1f}%</span>",
                    unsafe_allow_html=True
                )

            if isinstance(offer["url"], str) and offer["url"].startswith("http"):
                st.caption(f"[View on {offer['retailer']}]({offer['url']})")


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
