"""Presentation helpers: styling, value formatting and listing cards."""

import re
from datetime import date
from html import escape

from Options import BodyTypeOptions, CarMakes


DISPLAY_BODY_TYPES = {database_value: ui_label for ui_label, database_value in BodyTypeOptions.items()}
MAKE_LABELS = {label.lower(): label for label in CarMakes if label}
COLOR_SWATCHES = {
    "black": "#111111", "white": "#ffffff", "grey": "#8a8f98", "silver": "#c9cdd3",
    "blue": "#2563eb", "ligh": "#7dd3fc", "red": "#dc2626", "dark red": "#7f1d1d",
    "green": "#16a34a", "yellow": "#facc15", "brown": "#7c4a21", "orange": "#f97316",
    "purple": "#7c3aed",
}
MISSING = {"", "-", "nav"}
MAX_THUMBNAILS = 5

CSS = """
<style>
.car-card {display: grid; grid-template-columns: minmax(0, 340px) minmax(0, 1fr); gap: 22px;
    border: 1px solid rgba(128,128,128,.28); border-radius: 14px; padding: 16px; margin-bottom: 4px;}
.car-photo {display: block; aspect-ratio: 4 / 3; border-radius: 10px; overflow: hidden;
    background: rgba(128,128,128,.12);}
.car-photo img {width: 100%; height: 100%; object-fit: cover;}
.car-nophoto {display: flex; align-items: center; justify-content: center; opacity: .6;}
.car-thumbs {display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; margin-top: 6px;}
.car-thumbs a {position: relative; display: block; aspect-ratio: 4 / 3; border-radius: 6px; overflow: hidden;}
.car-thumbs img {width: 100%; height: 100%; object-fit: cover;}
.car-more {position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
    background: rgba(0,0,0,.6); color: #fff; font-weight: 600; font-size: .85rem;}
.car-info {display: flex; flex-direction: column; gap: 12px; min-width: 0;}
.car-head {display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 16px;}
.car-name {font-size: 1.3rem; font-weight: 700;}
.car-price {font-size: 1.6rem; font-weight: 800; white-space: nowrap;}
.car-title {opacity: .7; font-size: .9rem; line-height: 1.45; overflow: hidden;
    display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;}
.car-specs {display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 8px;}
.car-spec {background: rgba(128,128,128,.1); border-radius: 8px; padding: 7px 10px;}
.car-label {font-size: .7rem; text-transform: uppercase; letter-spacing: .05em; opacity: .6;}
.car-value {font-weight: 600; font-size: .95rem;}
.car-swatch {display: inline-block; width: .75em; height: .75em; border-radius: 50%; margin-right: 6px;
    border: 1px solid rgba(128,128,128,.6);}
.car-foot {display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
    gap: 10px; margin-top: auto;}
.car-badge {border-radius: 999px; padding: 4px 12px; font-size: .82rem; font-weight: 600;}
.badge-ok {background: rgba(22,163,74,.16); color: #16a34a;}
.badge-soon {background: rgba(217,119,6,.18); color: #d97706;}
.badge-bad {background: rgba(220,38,38,.16); color: #dc2626;}
.badge-unknown {background: rgba(128,128,128,.16);}
.car-card a.car-link {border: 1px solid rgba(128,128,128,.4); border-radius: 8px; padding: 7px 16px;
    font-weight: 600; text-decoration: none; color: inherit;}
.car-card a.car-link:hover {border-color: #ff4b4b; color: #ff4b4b;}
.filter-chips {display: flex; flex-wrap: wrap; gap: 6px;}
.filter-chips span {background: rgba(128,128,128,.14); border-radius: 999px; padding: 3px 12px; font-size: .85rem;}
@media (max-width: 800px) {.car-card {grid-template-columns: minmax(0, 1fr);}}
/* The -/+ buttons leave room for only two digits in the narrow sidebar columns. */
[data-testid="stSidebar"] [data-testid="stNumberInputStepDown"],
[data-testid="stSidebar"] [data-testid="stNumberInputStepUp"] {display: none;}
[data-testid="stSidebar"] [data-testid="stNumberInputField"] {padding-left: 8px; padding-right: 0;}
/* The "Press Enter" hint is drawn on top of the typed number. */
[data-testid="stSidebar"] [data-testid="stNumberInput"] [data-testid="InputInstructions"] {display: none;}
</style>
"""


def _clean(value):
    """Collapse the line breaks and non-breaking spaces found in SS.lv text."""
    text = " ".join(str(value or "").split())
    return "" if text.lower() in MISSING else text


def format_number(value, unit):
    if value is None:
        return "Not specified"
    return f"{round(value):,}".replace(",", " ") + f" {unit}"


def format_price(car):
    text = _clean(car.get("price"))
    # Only reformat plain prices, so that extra notes (VAT etc.) are not lost.
    if car.get("price_value") is not None and re.fullmatch(r"[\d, ]+€", text):
        return format_number(car["price_value"], "€")
    return text or "Price not specified"


def format_engine(value):
    size, _, fuel = _clean(value).partition(" ")
    if not size:
        return "Not specified"
    return f"{size} L {fuel}".strip()


def inspection_status(value, today=None):
    """Return (css class, label) for an SS.lv "MM.YYYY" technical inspection date."""
    text = _clean(value)
    match = re.fullmatch(r"(\d{1,2})\.(\d{4})", text)
    if not match:
        if text.lower().startswith("without"):
            return "badge-bad", "No technical inspection"
        return "badge-unknown", f"Inspection: {text or 'not specified'}"
    today = today or date.today()
    month, year = int(match.group(1)), int(match.group(2))
    months_left = (year - today.year) * 12 + month - today.month
    if months_left < 0:
        return "badge-bad", f"Inspection expired {text}"
    if months_left <= 2:
        return "badge-soon", f"Inspection ends soon: {text}"
    return "badge-ok", f"Inspection until {text}"


def car_name(car):
    make = car.get("make", "")
    model = car.get("model", "")
    model = model.upper() if len(model) <= 4 else model.title()
    name = f"{MAKE_LABELS.get(make, make.title())} {model}".strip()
    year = car.get("year_value")
    return f"{name} · {year}" if year else name


def _url(value):
    value = str(value or "")
    return escape(value) if value.startswith(("https://", "http://")) else ""


def _spec(label, value_html):
    return (f'<div class="car-spec"><div class="car-label">{label}</div>'
            f'<div class="car-value">{value_html}</div></div>')


def _color_html(value):
    color = _clean(value).replace("metalic", "metallic")
    if not color:
        return "Not specified"
    base = color.lower().replace(" metallic", "")
    swatch = COLOR_SWATCHES.get("ligh" if base.startswith("ligh") else base)
    dot = f'<span class="car-swatch" style="background:{swatch}"></span>' if swatch else ""
    return dot + escape(color)


def _photos_html(car, link):
    images = [url for url in map(_url, car.get("images") or [car.get("image")]) if url]
    if not images:
        return '<div class="car-photo car-nophoto">No photo</div>'
    main = f'<a class="car-photo" href="{images[0]}" target="_blank"><img src="{images[0]}" loading="lazy" alt="Car photo"></a>'
    rest = images[1:MAX_THUMBNAILS + 1]
    hidden = len(images) - 1 - len(rest)
    thumbs = []
    for index, url in enumerate(rest):
        href, overlay = url, ""
        if hidden > 0 and index == len(rest) - 1:
            href, overlay = link or url, f'<span class="car-more">+{hidden}</span>'
        thumbs.append(f'<a href="{href}" target="_blank"><img src="{url}" loading="lazy" alt="Car photo">{overlay}</a>')
    return main + (f'<div class="car-thumbs">{"".join(thumbs)}</div>' if thumbs else "")


def card_html(car):
    """Build one listing card. Everything scraped from SS.lv is escaped."""
    link = _url(car.get("link"))
    body = _clean(car.get("body_type"))
    specs = [
        _spec("Mileage", format_number(car.get("mileage_value"), "km")),
        _spec("Engine", escape(format_engine(car.get("engine")))),
        _spec("Gearbox", escape(_clean(car.get("gearbox")) or "Not specified")),
        _spec("Body type", escape(DISPLAY_BODY_TYPES.get(body, body) or "Not specified")),
        _spec("Color", _color_html(car.get("color"))),
        _spec("First registered", escape(_clean(car.get("year")) or "Not specified")),
    ]
    badge_class, badge_text = inspection_status(car.get("inspection"))
    button = f'<a class="car-link" href="{link}" target="_blank">View on SS.lv ↗</a>' if link else ""
    # Kept free of blank lines, which would make Markdown leave HTML mode.
    return "".join([
        '<div class="car-card"><div>', _photos_html(car, link), '</div><div class="car-info">',
        f'<div class="car-head"><div class="car-name">{escape(car_name(car))}</div>',
        f'<div class="car-price">{escape(format_price(car))}</div></div>',
        f'<div class="car-title">{escape(_clean(car.get("title")))}</div>',
        f'<div class="car-specs">{"".join(specs)}</div>',
        f'<div class="car-foot"><span class="car-badge {badge_class}">{escape(badge_text)}</span>{button}</div>',
        '</div></div>',
    ])


def chips_html(labels):
    return '<div class="filter-chips">' + "".join(f"<span>{escape(label)}</span>" for label in labels) + "</div>"
