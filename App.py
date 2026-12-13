from statistics import median

import streamlit as st
from webscaper import get_cars
from database import CarRepository
from Options import BodyTypeOptions, CarMakes
from ui import CSS, card_html, chips_html, format_number


PAGE_SIZE = 10
ENGINE_SIZES = [""] + [value / 10 for value in (
    0, 1, 3, *range(5, 41), *range(42, 51), *range(52, 65), 66, 68, 70, 73,
)]
COLORS = ["Black", "White", "Grey", "Blue", "Red", "Green", "Yellow", "Brown",
          "Dark red", "Light blue", "Orange", "Purple", "Silver"]
# Label -> (result key, highest first)
SORT_OPTIONS = {
    "Price: low to high": ("price_value", False),
    "Price: high to low": ("price_value", True),
    "Year: newest first": ("year_value", True),
    "Mileage: lowest first": ("mileage_value", False),
}


def change_page(delta):
    st.session_state["page"] += delta


def render_pagination(total_pages, key):
    if total_pages <= 1:
        return
    page = st.session_state["page"]
    prev_col, info_col, next_col = st.columns([1, 2, 1])
    prev_col.button("◀ Previous", key=f"prev_{key}", disabled=page == 0,
                    on_click=change_page, args=(-1,), width="stretch")
    info_col.markdown(f"<div style='text-align:center'>Page {page + 1} of {total_pages}</div>",
                      unsafe_allow_html=True)
    next_col.button("Next ▶", key=f"next_{key}", disabled=page >= total_pages - 1,
                    on_click=change_page, args=(1,), width="stretch")


def reset_page():
    st.session_state["page"] = 0


def format_range(label, low, high, unit=""):
    if low is None and high is None:
        return None
    if low is None:
        text = f"up to {high}"
    elif high is None:
        text = f"from {low}"
    else:
        text = f"{low}–{high}"
    return f"{label}: {text} {unit}".strip()


def describe_filters(min_year, max_year, min_price, max_price, min_cap, max_cap,
                     min_mileage, max_mileage, gearbox, body_type, color):
    """Return one short label per active filter."""
    parts = [
        format_range("Year", min_year, max_year),
        format_range("Price", min_price, max_price, "€"),
        format_range("Engine", min_cap, max_cap, "L"),
        format_range("Mileage", min_mileage, max_mileage, "km"),
        f"Gearbox: {', '.join(gearbox)}" if gearbox else None,
        f"Body type: {', '.join(body_type)}" if body_type else None,
        f"Color: {', '.join(color)}" if color else None,
    ]
    return [part for part in parts if part]


def render_search_form():
    """Draw the sidebar form; return (submitted, make, model, field values)."""
    with st.sidebar, st.form("car_search_form", clear_on_submit=False, border=False):
        st.header("Find a car")
        marka = st.selectbox("Make", list(CarMakes.keys()), key="make_input")
        modelis = st.text_input("Model", placeholder="e.g. X5, A4", key="model_input")
        submit = st.form_submit_button("Search", type="primary", width="stretch")

        st.caption("Optional filters")
        values = {}

        def number_pair(title, low_key, high_key, **options):
            low_col, high_col = st.columns(2)
            values[low_key] = low_col.number_input(
                f"{title} from", value=None, placeholder="Any", **options)
            values[high_key] = high_col.number_input(
                f"{title} to", value=None, placeholder="Any", **options)

        number_pair("Year", "min_year", "max_year", min_value=1900, max_value=2026, step=1)
        number_pair("Price €", "min_price", "max_price", min_value=0, step=100)
        number_pair("Mileage km", "min_mileage", "max_mileage", min_value=0, step=1000)

        low_col, high_col = st.columns(2)
        for column, key, label in ((low_col, "min_cap", "Engine from"), (high_col, "max_cap", "Engine to")):
            values[key] = column.selectbox(
                label, options=ENGINE_SIZES,
                format_func=lambda size: "Any" if size == "" else f"{size} L") or None

        values["gearbox"] = st.multiselect("Gearbox", options=["Automatic", "Manual"])
        values["body_type"] = st.multiselect("Body type", options=list(BodyTypeOptions.keys()))
        values["color"] = st.multiselect("Color", options=COLORS)
    return submit, marka, modelis, values


def run_search(marka, modelis, values):
    progress_bar = st.progress(0.0, text="Loading SS.lv pages...")

    def show_progress(stage, done, total):
        label = "Loading SS.lv pages" if stage == "pages" else "Processing listings"
        progress_bar.progress(done / total if total else 1.0, text=f"{label}: {done}/{total}")

    make, model = marka.strip().lower(), modelis.strip().lower()
    filters = dict(values, make=make, model=model,
                   body_type=[BodyTypeOptions[value] for value in values["body_type"]])

    with st.spinner("Searching..."):
        # SS.lv URLs use their own make names, e.g. "mercedes" for Mercedes-Benz.
        scraped_cars = get_cars(CarMakes[marka] or "", model.replace(" ", "-"), progress=show_progress)
        with CarRepository() as repository:
            repository.save_cars(scraped_cars, marka, modelis)
            if scraped_cars.is_complete:
                repository.remove_missing_cars(marka, modelis, scraped_cars.seen_ids)
            results = repository.search(**filters)
    progress_bar.empty()
    st.session_state["results"] = results
    st.session_state["search_title"] = f"{marka} {modelis.strip().upper()}".strip() or "All cars"
    st.session_state["search_filters"] = describe_filters(**values)
    st.session_state["incomplete"] = not scraped_cars.is_complete
    st.session_state["page"] = 0


def render_summary(cars):
    prices = [car["price_value"] for car in cars if car["price_value"] is not None]
    mileages = [car["mileage_value"] for car in cars if car["mileage_value"] is not None]
    columns = st.columns(4)
    columns[0].metric("Listings", len(cars), border=True)
    columns[1].metric("Cheapest", format_number(min(prices, default=None), "€"), border=True)
    columns[2].metric("Typical price", format_number(median(prices) if prices else None, "€"),
                      border=True, help="Median: half of the listings cost less, half cost more.")
    columns[3].metric("Typical mileage", format_number(median(mileages) if mileages else None, "km"),
                      border=True, help="Median of the listings that state a mileage.")


def sort_cars(cars, option):
    """Sort by the chosen value, keeping listings without it at the end."""
    key, descending = SORT_OPTIONS[option]
    known = sorted((car for car in cars if car[key] is not None),
                   key=lambda car: car[key], reverse=descending)
    return known + [car for car in cars if car[key] is None]


def render_results():
    cars = st.session_state["results"]

    st.subheader(st.session_state["search_title"])
    if st.session_state["search_filters"]:
        st.markdown(chips_html(st.session_state["search_filters"]), unsafe_allow_html=True)
    if st.session_state["incomplete"]:
        st.warning("Not everything could be loaded from SS.lv, so some results may be missing or outdated.")

    if not cars:
        st.info("No cars match this search. Try removing some filters.")
    else:
        render_summary(cars)
        sort_col, _ = st.columns([1, 2])
        option = sort_col.selectbox("Sort by", list(SORT_OPTIONS), on_change=reset_page)
        cars = sort_cars(cars, option)

        total_pages = (len(cars) + PAGE_SIZE - 1) // PAGE_SIZE
        st.session_state["page"] = min(st.session_state["page"], total_pages - 1)
        start = st.session_state["page"] * PAGE_SIZE

        render_pagination(total_pages, "top")
        for car in cars[start:start + PAGE_SIZE]:
            st.markdown(card_html(car), unsafe_allow_html=True)
        render_pagination(total_pages, "bottom")

    if st.button("Clear results"):
        st.session_state.clear()
        st.cache_data.clear()
        st.rerun()


def main():
    st.set_page_config(page_title="Car Search App", page_icon="🚗", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.title("🚗 Car Search")
    st.caption("SS.lv meklētājs")

    submit, marka, modelis, values = render_search_form()

    range_errors = [
        f"{label} From is greater than {label} To"
        for label, low, high in (
            ("Year", values["min_year"], values["max_year"]),
            ("Price", values["min_price"], values["max_price"]),
            ("Engine", values["min_cap"], values["max_cap"]),
            ("Mileage", values["min_mileage"], values["max_mileage"]),
        )
        if low is not None and high is not None and low > high
    ]
    if submit and range_errors:
        for error in range_errors:
            st.warning(error)
    elif submit:
        run_search(marka, modelis, values)

    if "results" in st.session_state:
        render_results()
    else:
        st.info("Choose a make and model in the sidebar, then press **Search**.")


if __name__ == "__main__":
    main()
