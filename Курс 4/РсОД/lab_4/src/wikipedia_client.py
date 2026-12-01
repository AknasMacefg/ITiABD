import csv
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import wikipediaapi


ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = ROOT / "regions.db"
DATA_MART_PATH = ROOT / "data_mart_web.csv"
OUTPUT_DIR = ROOT / "data" / "raw"
CACHE_PATH = ROOT / "data" / "cache" / "wikipedia_pages.json"
API_ERRORS_PATH = ROOT / "results" / "api_errors.csv"
WIKIDATA_USER_AGENT_DESCRIPTION = (
    "ITiABD Lab 4 read-only data collection "
    "(https://github.com/AknasMacefg/ITiABD)"
)
WIKIDATA_COUNTRY_RUSSIA_QID = "Q159"
WIKIDATA_SOURCE_LICENSE_NOTE = "Wikidata structured data is available under CC0."
WIKIPEDIA_SOURCE_LICENSE_NOTE = (
    "Wikipedia summary is truncated to 300 characters; attribute the linked article "
    "and comply with its CC BY-SA license."
)

SELECTED_CITIES = {
    101: ("Москва", "Moscow"),
    102: ("Санкт-Петербург", "Saint Petersburg"),
    103: ("Казань", "Kazan"),
    104: ("Екатеринбург", "Yekaterinburg"),
    105: ("Новосибирск", "Novosibirsk"),
    106: ("Нижний Новгород", "Nizhny Novgorod"),
}
MISSING_ARTICLE_TITLE = "Город_Которого_Нет_Lab4"
WIKIPEDIA_USER_AGENT = "ITiABD-Lab4/1.0 222690@edu.fa.ru"
CACHE_TTL = timedelta(hours=24)
REQUEST_DELAY_SECONDS = 1.0


def read_source_cities(database_path: Path) -> list[dict[str, object]]:
    with sqlite3.connect(database_path) as connection:
        rows = connection.execute(
            """
            SELECT city_id, city_name, region_name
            FROM cities
            ORDER BY city_id
            """
        ).fetchall()
    return [
        {"city_id": city_id, "city_name": city_name, "region_name": region_name}
        for city_id, city_name, region_name in rows
    ]


def read_mart_city_names(data_mart_path: Path) -> set[str]:
    with data_mart_path.open(encoding="utf-8-sig", newline="") as source_file:
        return {row["city_name"] for row in csv.DictReader(source_file)}


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build_stage_a() -> None:
    source_cities = read_source_cities(DATABASE_PATH)
    mart_city_names = read_mart_city_names(DATA_MART_PATH)
    cities_by_id = {int(city["city_id"]): city for city in source_cities}

    mapping_rows = []
    for city_id, (wiki_title, wiki_title_en) in SELECTED_CITIES.items():
        if city_id not in cities_by_id:
            raise ValueError(f"City ID {city_id} is missing from {DATABASE_PATH}")

        city = cities_by_id[city_id]
        city_name = str(city["city_name"])
        if city_name not in mart_city_names:
            raise ValueError(
                f"City {city_name!r} (ID {city_id}) is missing from {DATA_MART_PATH}"
            )

        mapping_rows.append(
            {
                "city_id": city_id,
                "city_name": city_name,
                "wiki_title": wiki_title,
                "wiki_title_en": wiki_title_en,
                "wikipedia_url": (
                    f"https://ru.wikipedia.org/wiki/"
                    f"{quote(wiki_title.replace(' ', '_'), safe='')}"
                ),
                "selection_note": (
                    "Russian Wikipedia API confirmed an existing, non-disambiguation "
                    "article; the lead identifies the city."
                ),
            }
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(
        OUTPUT_DIR / "cities_source.csv",
        ["city_id", "city_name", "region_name"],
        source_cities,
    )
    write_csv(
        OUTPUT_DIR / "cities_wikipedia_mapping.csv",
        [
            "city_id",
            "city_name",
            "wiki_title",
            "wiki_title_en",
            "wikipedia_url",
            "selection_note",
        ],
        mapping_rows,
    )
    write_csv(
        OUTPUT_DIR / "wiki_missing_test.csv",
        ["wiki_title", "expected_status"],
        [{"wiki_title": MISSING_ARTICLE_TITLE, "expected_status": "missing"}],
    )


def current_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_cache(cache_path: Path) -> dict[str, dict[str, Any]]:
    if not cache_path.exists():
        return {}
    with cache_path.open(encoding="utf-8") as cache_file:
        cache = json.load(cache_file)
    if not isinstance(cache, dict):
        raise ValueError(f"Wikipedia cache must be a JSON object: {cache_path}")
    return cache


def save_cache(cache_path: Path, cache: dict[str, dict[str, Any]]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = cache_path.with_suffix(".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as cache_file:
        json.dump(cache, cache_file, ensure_ascii=False, indent=2)
        cache_file.write("\n")
    temporary_path.replace(cache_path)


def cached_entry(
    cache: dict[str, dict[str, Any]], wiki_title: str, now: datetime
) -> dict[str, Any] | None:
    entry = cache.get(wiki_title)
    if entry is None:
        return None

    retrieved_at = datetime.fromisoformat(entry["retrieved_at"])
    age = now - retrieved_at
    if timedelta(0) <= age < CACHE_TTL:
        return entry
    return None


def append_api_error(
    error_path: Path,
    city_id: str | int | None,
    city_name: str,
    wiki_title: str,
    error_type: str,
    error_reason: str,
    source: str,
) -> None:
    error_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not error_path.exists() or error_path.stat().st_size == 0
    with error_path.open("a", encoding="utf-8-sig", newline="") as error_file:
        writer = csv.DictWriter(
            error_file,
            fieldnames=[
                "retrieved_at",
                "city_id",
                "city_name",
                "wiki_title",
                "error_type",
                "error_reason",
                "source",
            ],
        )
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "retrieved_at": current_timestamp(),
                "city_id": city_id,
                "city_name": city_name,
                "wiki_title": wiki_title,
                "error_type": error_type,
                "error_reason": error_reason,
                "source": source,
            }
        )


def page_error_type(error: wikipediaapi.WikipediaException) -> str:
    if isinstance(error, wikipediaapi.WikiRateLimitError):
        return "rate_limited"
    if isinstance(error, wikipediaapi.WikiHttpTimeoutError):
        return "timeout"
    if isinstance(error, wikipediaapi.WikiConnectionError):
        return "connection_error"
    if isinstance(error, wikipediaapi.WikiInvalidJsonError):
        return "invalid_response"
    if isinstance(error, wikipediaapi.WikiHttpError):
        return f"http_{error.status_code}"
    return "wikipedia_api_error"


def fetch_page(
    wiki: wikipediaapi.Wikipedia,
    wiki_title: str,
    city_id: str | int | None,
    city_name: str,
    cache: dict[str, dict[str, Any]],
    error_path: Path,
    force_refresh: bool,
) -> dict[str, Any] | None:
    now = datetime.now(timezone.utc)
    if not force_refresh:
        entry = cached_entry(cache, wiki_title, now)
        if entry is not None:
            if entry["status"] == "missing":
                append_api_error(
                    error_path,
                    city_id,
                    city_name,
                    wiki_title,
                    "not_found",
                    "Wikipedia page does not exist (cached result).",
                    "cache",
                )
                return None
            if entry["status"] == "ok" and isinstance(entry.get("page"), dict):
                result = dict(entry["page"])
                result.update(
                    {
                        "city_id": int(city_id) if city_id else None,
                        "city_name": city_name,
                        "wiki_title": wiki_title,
                    }
                )
                return result
            raise ValueError(f"Invalid cached entry for Wikipedia title {wiki_title!r}")

    page = wiki.page(wiki_title)
    try:
        exists = page.exists()
        if not isinstance(exists, bool):
            raise ValueError("Wikipedia API returned a non-boolean exists() result.")
        if not exists:
            retrieved_at = current_timestamp()
            cache[wiki_title] = {
                "retrieved_at": retrieved_at,
                "status": "missing",
            }
            save_cache(CACHE_PATH, cache)
            append_api_error(
                error_path,
                city_id,
                city_name,
                wiki_title,
                "not_found",
                "Wikipedia page does not exist.",
                "network",
            )
            return None

        time.sleep(REQUEST_DELAY_SECONDS)
        title = page.title
        url = page.fullurl
        summary = page.summary
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Wikipedia API returned an empty or invalid page title.")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise ValueError("Wikipedia API returned an empty or invalid page URL.")
        if not isinstance(summary, str):
            raise ValueError("Wikipedia API returned an invalid summary.")

        result = {
            "city_id": int(city_id) if city_id else None,
            "city_name": city_name,
            "wiki_title": wiki_title,
            "title": title,
            "url": url,
            "summary": summary[:300],
            "retrieved_at": current_timestamp(),
        }
        cache[wiki_title] = {
            "retrieved_at": result["retrieved_at"],
            "status": "ok",
            "page": result,
        }
        save_cache(CACHE_PATH, cache)
        return result
    except wikipediaapi.WikipediaException as error:
        append_api_error(
            error_path,
            city_id,
            city_name,
            wiki_title,
            page_error_type(error),
            str(error),
            "network",
        )
        return None
    except ValueError as error:
        append_api_error(
            error_path,
            city_id,
            city_name,
            wiki_title,
            "invalid_response",
            str(error),
            "network",
        )
        return None


def read_mapping() -> list[dict[str, str]]:
    mapping_path = OUTPUT_DIR / "cities_wikipedia_mapping.csv"
    with mapping_path.open(encoding="utf-8-sig", newline="") as mapping_file:
        return list(csv.DictReader(mapping_file))


def read_missing_test() -> list[dict[str, str]]:
    test_path = OUTPUT_DIR / "wiki_missing_test.csv"
    with test_path.open(encoding="utf-8-sig", newline="") as test_file:
        return list(csv.DictReader(test_file))


def build_stage_b(force_refresh: bool = False) -> None:
    cache = load_cache(CACHE_PATH)
    wiki = wikipediaapi.Wikipedia(
        user_agent=WIKIPEDIA_USER_AGENT,
        language="ru",
        timeout=15.0,
        max_retries=2,
        retry_wait=2.0,
    )

    results = []
    for row in read_mapping():
        result = fetch_page(
            wiki,
            row["wiki_title"],
            row["city_id"],
            row["city_name"],
            cache,
            API_ERRORS_PATH,
            force_refresh,
        )
        if result is not None:
            results.append(result)
        time.sleep(REQUEST_DELAY_SECONDS)

    for test_case in read_missing_test():
        fetch_page(
            wiki,
            test_case["wiki_title"],
            None,
            "",
            cache,
            API_ERRORS_PATH,
            force_refresh,
        )

    pages_path = OUTPUT_DIR / "wikipedia_pages.json"
    with pages_path.open("w", encoding="utf-8", newline="\n") as output_file:
        json.dump(
            {
                "language": "ru",
                "generated_at": current_timestamp(),
                "pages": results,
            },
            output_file,
            ensure_ascii=False,
            indent=2,
        )
        output_file.write("\n")

    if hasattr(wiki, "close"):
        wiki.close()
