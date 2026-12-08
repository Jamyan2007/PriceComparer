# PRICEWISE — Product Price Comparison

PRICEWISE is a student data-science project for searching product listings and comparing listed prices across retailers. It includes a Streamlit web app and a Jupyter Notebook explaining the data analysis.

## Features

- Search product titles and categories.
- Filter results by retailer and price range.
- View product images when an image URL is available.
- Compare similar listings from different retailers.
- Highlight the cheapest listing in a comparison.
- Show a discount only when both the current price and original price are supplied by the dataset.
- Show a Mongolian Unegui comparison only when a close title match with a valid MNT price is found. If there is no match, the Mongolian comparison tab is hidden.
- Download search results as CSV.

## Project files

```text
PRICEWISE/
├── app.py
├── PRICEWISE.ipynb
├── README.md
├── requirements.txt
├── .gitignore
└── data/
    ├── catalog.csv.gz
    └── unegui.csv
```

## Run locally

1. Install Python 3.10 or newer.
2. Open a terminal in this project folder.
3. Install the libraries:

   ```bash
   pip install -r requirements.txt
   ```

4. Start the app:

   ```bash
   streamlit run app.py
   ```

5. Open the local address shown in the terminal (usually `http://localhost:8501`).

To open the notebook, run `jupyter notebook` and select `PRICEWISE.ipynb`.

## Deploy on Streamlit Community Cloud

1. Create a GitHub repository and upload the contents of this folder, including the `data` folder.
2. Open Streamlit Community Cloud and connect your GitHub account.
3. Select this repository, the branch you uploaded, and `app.py` as the app file.
4. Deploy.

Keep `catalog.csv.gz` and `unegui.csv` in the `data` folder. The app reads them using paths relative to `app.py`.

## Data and limitations

- The product catalogue contains 196,735 normalized records from Best Buy, Amazon, SHEIN and Alibaba source files supplied for this project.
- Amazon records cover 21–30 August 2025. The supplied Best Buy and SHEIN files do not provide a reliable capture date. Alibaba contains supplier price tiers and may have minimum-order requirements.
- The Unegui file supplied for this project contains 1,000 vehicle listings with asking prices. It is not a general electronics or clothing catalogue, so it will normally not match the retail products in this project. The app does not display an empty or fabricated Mongolian comparison when no close match exists.
- All dataset prices are saved snapshots, not live prices. The app does not fetch live retailer prices.
- Currency is shown as supplied or inferred from the source dataset. The MNT conversion rate in the sidebar is an editable reference value, not a live exchange-rate feed.
- Similar-title matching is a screening method, not proof that two listings are identical. Check model, specifications, condition and seller details before purchasing.
- A discount is calculated only when the source provides both a current price and a higher original price. Missing original prices are not estimated.

## Data sources

The datasets were supplied for this project and normalized into `data/catalog.csv.gz`. The source archive names and known date/currency limitations are recorded in `data/data_manifest.json` in the preparation materials. The Unegui CSV contains listing codes, titles, URLs, displayed price text and numeric MNT prices.

## Academic note

This project demonstrates data cleaning, exploratory analysis, text-based product matching, price comparison and a simple interactive Streamlit interface. It should not be presented as a live shopping or price-tracking service.
