"""SQLite storage and query helpers for scraped SS.lv advertisements."""

import json
import re
import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).with_name("cars.sqlite3")


def _number(value, decimal=False):
    """Extract the first number from a value displayed by SS.lv."""
    if value is None:
        return None
    text = str(value).replace("\u00a0", " ")
    # List pages shorten mileage to thousands, e.g. "393 thd." or "9.3 thd.".
    thousands = re.search(r"(\d+(?:\.\d+)?)\s*thd", text)
    if thousands:
        return round(float(thousands.group(1)) * 1000)
    if not decimal:
        # SS.lv uses "," and spaces as thousands separators, e.g. "4,550 \u20ac".
        match = re.search(r"\d+", text.replace(",", "").replace(" ", ""))
        return int(match.group()) if match else None
    match = re.search(r"\d+(?:\.\d+)?", text.replace(",", ".").replace(" ", ""))
    return float(match.group()) if match else None


# SS.lv stores some colors with typos, so the UI label maps to the stored prefix.
COLOR_PREFIXES = {"Light blue": "Ligh"}


class CarRepository:
    def __init__(self, path=DATABASE_PATH):
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self._create_schema()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _create_schema(self):
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS cars (
                listing_id TEXT PRIMARY KEY,
                make TEXT NOT NULL, model TEXT NOT NULL, title TEXT,
                year_text TEXT, year INTEGER, engine_text TEXT, engine_capacity REAL,
                mileage_text TEXT, mileage INTEGER, price_text TEXT, price INTEGER,
                link TEXT NOT NULL, image TEXT, images_json TEXT NOT NULL DEFAULT '[]',
                color TEXT, body_type TEXT, gearbox TEXT, inspection TEXT,
                scraped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_cars_search
                ON cars(make, model, year, price, engine_capacity, mileage);
            -- Which listings each complete SS.lv search returned. cars.model is not
            -- enough: a later "325" search relabels cars found by "3-series".
            CREATE TABLE IF NOT EXISTS searches (
                make TEXT NOT NULL, model TEXT NOT NULL, listing_ids TEXT NOT NULL,
                scraped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (make, model)
            );
            """
        )
        self.connection.commit()
        self._repair_numbers()

    def _repair_numbers(self):
        """Once per database, re-parse numbers saved by an older, buggy parser."""
        if self.connection.execute("PRAGMA user_version").fetchone()[0] >= 1:
            return
        rows = self.connection.execute(
            "SELECT listing_id, year_text, year, mileage_text, mileage, price_text, price FROM cars"
        ).fetchall()
        updates = []
        for row in rows:
            fixed = (_number(row["year_text"]), _number(row["mileage_text"]), _number(row["price_text"]))
            if fixed != (row["year"], row["mileage"], row["price"]):
                updates.append((*fixed, row["listing_id"]))
        if updates:
            self.connection.executemany(
                "UPDATE cars SET year = ?, mileage = ?, price = ? WHERE listing_id = ?", updates
            )
        self.connection.execute("PRAGMA user_version = 1")
        self.connection.commit()

    def save_cars(self, cars, make, model):
        """Insert new advertisements or refresh ones already in the database."""
        rows, partial_rows = [], []
        for car in cars:
            row = (
                # Without a searched model ("All models") the ad link tells it.
                str(car["id"]), make.lower(), model.lower() or car.get("model", ""), car.get("title"),
                car.get("year"), _number(car.get("year")),
                car.get("engine"), _number(car.get("engine"), decimal=True),
                car.get("mileage"), _number(car.get("mileage")),
                car.get("price"), _number(car.get("price")), car.get("link"),
                car.get("image"), json.dumps(car.get("images", [])), car.get("color"),
                car.get("body_type"), car.get("gearbox"), car.get("inspection"),
            )
            (partial_rows if car.get("partial") else rows).append(row)

        insert = """
            INSERT INTO cars (
                listing_id, make, model, title, year_text, year, engine_text,
                engine_capacity, mileage_text, mileage, price_text, price, link,
                image, images_json, color, body_type, gearbox, inspection
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        # An "All models" search keeps the model an earlier search gave the ad.
        new_model = "excluded.model" if model else "COALESCE(NULLIF(cars.model, ''), excluded.model)"
        # Ads whose own page failed must not overwrite what is already saved.
        self.connection.executemany(insert + "ON CONFLICT(listing_id) DO NOTHING", partial_rows)
        self.connection.executemany(
            insert + f"""
            ON CONFLICT(listing_id) DO UPDATE SET
                make=excluded.make, model={new_model}, title=excluded.title,
                year_text=excluded.year_text, year=excluded.year,
                engine_text=excluded.engine_text, engine_capacity=excluded.engine_capacity,
                mileage_text=excluded.mileage_text, mileage=excluded.mileage,
                price_text=excluded.price_text, price=excluded.price, link=excluded.link,
                image=excluded.image, images_json=excluded.images_json, color=excluded.color,
                body_type=excluded.body_type, gearbox=excluded.gearbox,
                inspection=excluded.inspection, scraped_at=CURRENT_TIMESTAMP
            """, rows,
        )
        self.connection.commit()

    def save_search(self, make, model, listing_ids):
        """Remember the result of a complete SS.lv search."""
        self.connection.execute(
            "INSERT OR REPLACE INTO searches (make, model, listing_ids) VALUES (?, ?, ?)",
            (make.lower(), model.lower(), json.dumps(sorted(str(i) for i in listing_ids))),
        )
        self.connection.commit()

    def get_search(self, make, model, max_age_hours):
        """Return (listing ids, age in minutes), or None if there is no recent search."""
        row = self.connection.execute(
            """
            SELECT listing_ids, (julianday('now') - julianday(scraped_at)) * 1440 AS age
            FROM searches WHERE make = ? AND model = ?
            """, (make.lower(), model.lower()),
        ).fetchone()
        if row is None or row["age"] >= max_age_hours * 60:
            return None
        return json.loads(row["listing_ids"]), max(0, int(row["age"]))

    def remove_missing_cars(self, make, model, active_ids):
        """Remove cars absent from a complete SS.lv result set.

        An empty model means the result set covers every model of the make.
        """
        query = "DELETE FROM cars WHERE make = ? AND listing_id NOT IN (SELECT value FROM json_each(?))"
        parameters = [make.lower(), json.dumps([str(i) for i in active_ids])]
        if model:
            query += " AND model = ?"
            parameters.append(model.lower())
        self.connection.execute(query, parameters)
        self.connection.commit()

    def search(self, make=None, model=None, min_year=None, max_year=None,
               min_price=None, max_price=None, min_cap=None, max_cap=None,
               min_mileage=None, max_mileage=None, gearbox=None, body_type=None,
               color=None, listing_ids=None):
        """Return cars using only SQL filters and bound parameters."""
        where, params = [], []

        def range_filter(column, minimum, maximum):
            if minimum is not None:
                where.append(f"{column} >= ?")
                params.append(minimum)
            if maximum is not None:
                where.append(f"{column} <= ?")
                params.append(maximum)

        if listing_ids is not None:
            where.append("listing_id IN (SELECT value FROM json_each(?))")
            params.append(json.dumps([str(i) for i in listing_ids]))
        if make:
            where.append("make = ?")
            params.append(make.lower())
        if model:
            where.append("model = ?")
            params.append(model.lower())
        range_filter("year", min_year, max_year)
        range_filter("price", min_price, max_price)
        range_filter("engine_capacity", min_cap, max_cap)
        range_filter("mileage", min_mileage, max_mileage)
        if body_type:
            where.append(f"body_type IN ({','.join('?' for _ in body_type)})")
            params.extend(body_type)
        # Gearbox is stored as e.g. "Automatic 6 speed", so match by prefix.
        if gearbox:
            where.append("(" + " OR ".join("gearbox LIKE ? COLLATE NOCASE" for _ in gearbox) + ")")
            params.extend(f"{value}%" for value in gearbox)
        if color:
            where.append("(" + " OR ".join("color LIKE ? COLLATE NOCASE" for _ in color) + ")")
            params.extend(f"{COLOR_PREFIXES.get(value, value)}%" for value in color)

        query = "SELECT * FROM cars"
        if where:
            query += " WHERE " + " AND ".join(where)
        query += " ORDER BY scraped_at DESC, price ASC"
        result = self.connection.execute(query, params).fetchall()
        cars = []
        for row in result:
            car = dict(row)
            car.update({
                "year_value": car["year"], "mileage_value": car["mileage"],
                "price_value": car["price"],
                "id": car.pop("listing_id"), "year": car.pop("year_text"),
                "engine": car.pop("engine_text"), "mileage": car.pop("mileage_text"),
                "price": car.pop("price_text"), "images": json.loads(car.pop("images_json")),
            })
            cars.append(car)
        return cars

    def close(self):
        self.connection.close()
