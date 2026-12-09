from difflib import SequenceMatcher
from pathlib import Path
import re
import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"

st.set_page_config(
    page_title="PRICEWISE",
    page_icon="🛍️",
    layout="wide"
)


@st.cache_data
def load_data():
    path = DATA / "catalog.csv.gz"

    if not path.exists():
        st.error("catalog.csv.gz is missing from the data folder.")
        st.stop()

    if path.stat().st_size < 1000:
        st.error("catalog.csv.gz appears empty or incomplete. Re-upload the original catalogue.")
        st.stop()

    try:
        df = pd.read_csv(
            path,
            compression="gzip",
            low_memory=False
        )
    except (pd.errors.EmptyDataError, EOFError, OSError) as e:
        st.error(
            "The catalogue is empty, corrupted, or not a valid gzip CSV. "
            "Please upload the original catalog.csv.gz again."
        )
        st.stop()

    if df.empty or "title" not in df.columns:
        st.error("The catalogue does not contain valid product records.")
        st.stop()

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
