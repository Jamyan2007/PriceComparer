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
    df = pd.read_csv(path, compression="gzip", dtype={"gtin": str}, low_memory=False)

    for column in ["category", "image_url", "gtin", "original_price", "url", "search_title"]:
        if column not in df.columns:
            df[column] = None

    df["title"] = df["title"].fillna("").astype(str)
    df["retailer"] = df["retailer"].fillna("Unknown").astype(str)
    df["currency"] = df["currency"].fillna("USD").astype(str).str.upper()
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["original_price"] = pd.to_numeric(df["original_price"], errors="coerce")
    df["gtin"] = df["gtin"].fillna("").astype(str).str.replace(r"\.0$", "", regex=True)

    if "market_type" in df.columns and df["market_type"].notna().any():
        df = df[df["market_type"].astype(str).str.lower().eq("retail")]

    return df[df["price"].notna() & (df["price"] > 0)].copy()


@st.cache_data
def load_unegui():
    path = DATA / "unegui.csv"
    if not path.exists():
        return pd.DataFrame(columns=["title", "price_mnt", "url"])

    df = pd.read_csv(path, low_memory=False)
    if "price_mnt" not in df.columns and "price" in df.columns:
        df["price_mnt"] = df["price"]
    if "url" not in df.columns:
        df["url"] = ""

    df["title"] = df["title"].fillna("").astype(str)
    df["price_mnt"] = pd.to_numeric(df["price_mnt"], errors="coerce")
    return df[df["price_mnt"].notna() & (df["price_mnt"] > 0)].copy()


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

    # The supplied Unegui file is mainly vehicle listings. A general car search
    # should therefore show those listings even when the word "car" is absent.
    vehicle_words = {"car", "cars", "vehicle", "vehicles", "auto", "automobile"}
    if query_clean in vehicle_words:
        return listings

    words = [word for word in query_clean.split() if len(word) > 1]
    mask = listings["title"].str.contains(query, case=False, regex=False, na=False)
    if not mask.any() and words:
        mask = listings["title"].apply(
            lambda title: any(word in clean_text(title).split() for word in words)
        )
    return listings[mask].copy()


def product_group_key(row):
    gtin = str(row.get("gtin", "")).strip()
    if gtin and gtin.lower() not in {"nan", "none"}:
        return "gtin:" + gtin
    return "title:" + clean_text(row.get("title", ""))
