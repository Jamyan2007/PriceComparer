
# PRODUCT COMPARISON

st.subheader("Price Comparison")

# Find similar products from all selected stores
for _, product in (
    found.sort_values("price_mnt")
    .drop_duplicates("group")
    .head(5)
    .iterrows()
):

    title = product["title"]
    offers = found.copy()

    # Find listings with similar product titles
    offers["similarity"] = offers["title"].apply(
        lambda x: SequenceMatcher(
            None, clean(title), clean(x)
        ).ratio()
    )

    offers = offers[offers["similarity"] >= 0.55]

    # Keep the cheapest offer from each store
    offers = (
        offers.sort_values("price_mnt")
        .drop_duplicates("retailer")
        .sort_values("price_mnt")
    )

    if offers.empty:
        continue

    cheapest = offers.iloc[0]["price_mnt"]
    local_item = match_unegui(title, local)

    with st.container(border=True):

        image = product["image_url"]

        if isinstance(image, str) and image.startswith("http"):
            st.image(image, width=150)

        st.markdown(f"### {title}")

        st.markdown(
            f"**Cheapest price: ₮{cheapest:,.0f}**"
        )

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
        if local_item is not None:
            local_price = float(local_item["price_mnt"])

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
            elif difference < -0.05:
                cols[3].markdown(
                    f"<span style='color:#16a34a;font-weight:bold'>"
                    f"{difference:.1f}%</span>",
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
