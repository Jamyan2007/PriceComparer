from difflib import SequenceMatcher
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

DATA = Path(__file__).parent / "data"
st.set_page_config(page_title="Price Compare", page_icon="🛒", layout="wide")


def clean_code(value):
    """Product code as text, or '' when missing."""
    text = str(value).strip().removesuffix(".0")
    return "" if text.lower() in ("", "nan", "none") else text


@st.cache_data
def load_catalog():
    df = pd.read_csv(DATA / "catalog.csv.gz", dtype={"gtin": str})
    for col in ["category", "market_type", "image_url", "gtin", "original_price"]:
        if col not in df:
            df[col] = None
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(df["original_price"], errors="coerce")
    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown")
    df["gtin"] = df["gtin"].map(clean_code)
    if df["market_type"].notna().any():
        df = df[df["market_type"] == "retail"]
    return df[df["price"] > 0].reset_index(drop=True)


@st.cache_data
def load_unegui():
    df = pd.read_csv(DATA / "unegui.csv")
    df["price_mnt"] = pd.to_numeric(df["price_mnt"], errors="coerce")
    df["title"] = df["title"].fillna("").astype(str)
    return df[df["price_mnt"] > 0]


def find_similar(chosen, products):
    others = products[(products["retailer"] != chosen["retailer"])
                      & (products["currency"] == chosen["currency"])]
    name = chosen["title"].lower()
    matcher = SequenceMatcher(None)
    matcher.set_seq2(name)
    found = []
    for index, title, code in zip(others.index, others["title"], others["gtin"]):
        if chosen["gtin"] and code == chosen["gtin"]:
            found.append((1.0, index))
            continue
        matcher.set_seq1(title.lower())
        # the two quick checks skip titles that cannot reach 0.88
        if matcher.real_quick_ratio() >= 0.88 and matcher.quick_ratio() >= 0.88:
            score = matcher.ratio()
            if score >= 0.88:
                found.append((score, index))
    rows = others.loc[[i for _, i in sorted(found, reverse=True)]]
    return rows.drop_duplicates("retailer")


st.title("🛒 Product Price Comparison")
st.caption("Saved dataset prices, not live prices. Check the store before buying.")

if not (DATA / "catalog.csv.gz").exists():
    st.error("Put catalog.csv.gz inside the data folder.")
    st.stop()

products = load_catalog()

st.sidebar.header("Search")
word = st.sidebar.text_input("Product name", "headphones").strip()
stores = st.sidebar.multiselect("Stores", sorted(products["retailer"].unique()),
                                default=sorted(products["retailer"].unique()))
rate = st.sidebar.number_input("MNT per 1 USD", min_value=1.0, value=3614.09,
                               help="Check today's rate and update it.")

pool = products[products["retailer"].isin(stores)]
results = pool[pool["title"].str.contains(word, case=False, regex=False)
               | pool["category"].fillna("").astype(str).str.contains(word, case=False, regex=False)]

if results.empty:
    st.warning("No products found. Try another word or select more stores.")
    st.stop()

low, high = float(results["price"].min()), float(results["price"].max())
if low < high:
    low, high = st.sidebar.slider("Price range", low, high, (low, high))
    results = results[results["price"].between(low, high)]
if results.empty:
    st.warning("Nothing in that price range.")
    st.stop()

overview, compare, mongolia = st.tabs(["Overview", "Compare stores", "Mongolia"])

with overview:
    a, b, c = st.columns(3)
    a.metric("Products", f"{len(results):,}")
    b.metric("Middle price", f"{results['price'].median():,.2f}")
    c.metric("Cheapest", f"{results['price'].min():,.2f}")
    st.plotly_chart(px.histogram(results, x="price", color="retailer",
                                 title="How prices are spread"))
    st.plotly_chart(px.box(results, x="retailer", y="price",
                           title="Price range by store"))
    table = results[["retailer", "title", "price", "original_price", "currency"]]
    st.dataframe(table, hide_index=True)
    st.download_button("Download these results",
                       table.to_csv(index=False).encode("utf-8-sig"), "results.csv")

labels = results["title"].str[:90] + " (" + results["retailer"] + ")"
picked = st.sidebar.selectbox("Choose a product", results.index, format_func=lambda i: labels[i])
chosen = results.loc[picked]

with compare:
    st.subheader(chosen["title"])
    if isinstance(chosen["image_url"], str) and chosen["image_url"].startswith("http"):
        st.image(chosen["image_url"], width=250)
    if chosen["original_price"] > chosen["price"]:
        off = (chosen["original_price"] - chosen["price"]) / chosen["original_price"]
        st.success(f"Store discount: {off:.0%}")

    matches = find_similar(chosen, pool)
    table = pd.concat([chosen.to_frame().T, matches])[["retailer", "title", "price", "currency"]]
    table["price"] = table["price"].astype(float)
    table = table.sort_values("price")
    table["difference"] = table["price"] - table["price"].min()

    if matches.empty:
        st.info("No close match in another store.")
    else:
        st.plotly_chart(px.bar(table, x="retailer", y="price", title="Same product, different stores"))
        st.caption("Names are similar, but check model, size and colour.")
    st.dataframe(table, hide_index=True)

with mongolia:
    if not (DATA / "unegui.csv").exists():
        st.info("Put unegui.csv inside the data folder to use this tab.")
    else:
        local = load_unegui()
        term = st.text_input("Search Unegui titles (try чихэвч or a model name)", word)
        near = local[local["title"].str.contains(term.strip(), case=False, regex=False)]
        if near.empty:
            st.info("No Unegui listings with that word.")
        elif chosen["currency"] != "USD":
            st.info("Choose a product priced in USD to compare.")
        else:
            near = near.sort_values("price_mnt")
            st.plotly_chart(px.histogram(near, x="price_mnt", title="Unegui asking prices (₮)"))
            index = st.selectbox("Pick the listing that is really the same product",
                                 near.index, index=None,
                                 format_func=lambda i: f"{near.at[i, 'title'][:80]} - {near.at[i, 'price_mnt']:,.0f} ₮")
            if index is not None:
                abroad = float(chosen["price"]) * rate
                here = float(near.at[index, "price_mnt"])
                x, y = st.columns(2)
                x.metric("Dataset price in ₮", f"{abroad:,.0f}")
                y.metric("Unegui price in ₮", f"{here:,.0f}", f"{(here - abroad) / abroad:+.1%}",
                         delta_color="inverse")
                if "url" in near:
                    st.link_button("Open listing", near.at[index, "url"])
        st.caption("Unegui ads may be used items. Shipping and taxes are not included.")
