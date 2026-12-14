import csv
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from .wikipedia_client import (
    API_ERRORS_PATH,
    DATABASE_PATH,
    OUTPUT_DIR,
    REQUEST_DELAY_SECONDS,
    ROOT,
    WIKIDATA_COUNTRY_RUSSIA_QID,
    WIKIDATA_SOURCE_LICENSE_NOTE,
    WIKIDATA_USER_AGENT_DESCRIPTION,
    WIKIPEDIA_SOURCE_LICENSE_NOTE,
    append_api_error,
    current_timestamp,
    read_mapping,
    read_source_cities,
    write_csv,
)


def normalized_label(value: str) -> str:
    return unicodedata.normalize("NFKC", value).casefold().replace("ё", "е").strip()


def wikidata_time_key(value: Any) -> tuple[int, int, int] | None:
    if value is None or not hasattr(value, "year"):
        return None

    precision = int(value.precision)
    year = int(value.year)
    month = int(value.month or 0) if precision >= 10 else 0
    day = int(value.day or 0) if precision >= 11 else 0
    return year, month, day


def wikidata_time_string(value: Any) -> str | None:
    date_key = wikidata_time_key(value)
    if date_key is None:
        return None

    year, month, day = date_key
    precision = int(value.precision)
    formatted_year = f"{year:04d}" if year >= 0 else f"-{abs(year):04d}"
    if precision >= 11:
        return f"{formatted_year}-{month:02d}-{day:02d}"
    if precision >= 10:
        return f"{formatted_year}-{month:02d}"
    return formatted_year


def claim_target(claim: Any) -> Any | None:
    return claim.getTarget()


def claim_target_qid(claim: Any) -> str | None:
    target = claim_target(claim)
    if target is None or not hasattr(target, "title"):
        return None
    qid = target.title()
    return qid if isinstance(qid, str) and re.fullmatch(r"Q\d+", qid) else None


def claim_dates(claim: Any) -> dict[str, Any]:
    qualifiers = getattr(claim, "qualifiers", {})
    dates: dict[str, Any] = {}
    for property_id in ("P585", "P580", "P582"):
        qualifier_dates = []
        for date_claim in qualifiers.get(property_id, []):
            date_value = claim_target(date_claim)
            date_key = wikidata_time_key(date_value)
            if date_key is not None:
                qualifier_dates.append(
                    {
                        "date": wikidata_time_string(date_value),
                        "sort_key": date_key,
                    }
                )
        dates[property_id] = qualifier_dates
    return dates


def claim_is_current(claim: Any, as_of: tuple[int, int, int]) -> bool:
    if getattr(claim, "rank", "normal") == "deprecated":
        return False
    dates = claim_dates(claim)
    starts = [date["sort_key"] for date in dates["P580"]]
    ends = [date["sort_key"] for date in dates["P582"]]
    if starts and min(starts) > as_of:
        return False
    if ends and max(ends) < as_of:
        return False
    return True


def numeric_population(value: Any) -> int | float | None:
    amount = getattr(value, "amount", value)
    if isinstance(amount, Decimal):
        return int(amount) if amount == amount.to_integral_value() else float(amount)
    if isinstance(amount, (int, float)):
        return amount
    return None


def population_summary(claims: list[Any]) -> dict[str, Any]:
    assertions = []
    dated_candidates = []
    for index, claim in enumerate(claims):
        value = claim_target(claim)
        amount = numeric_population(value)
        dates = claim_dates(claim)["P585"]
        latest_date = max(dates, key=lambda date: date["sort_key"]) if dates else None
        rank = str(getattr(claim, "rank", "normal"))
        unit = getattr(value, "unit", None)
        assertion = {
            "rank": rank,
            "value": amount,
            "unit": unit,
            "dates": [date["date"] for date in dates],
            "selected": False,
        }
        assertions.append(assertion)
        if rank != "deprecated" and latest_date is not None and amount is not None:
            dated_candidates.append(
                (
                    latest_date["sort_key"],
                    rank == "preferred",
                    index,
                    amount,
                    latest_date["date"],
                    rank,
                )
            )

    selected = max(dated_candidates, default=None)
    if selected is None:
        status = "no_dated_non_deprecated_claims"
        if not claims:
            status = "no_population_claims"
        return {
            "population": None,
            "population_date": None,
            "population_rank": None,
            "population_status": status,
            "population_claim_count": len(claims),
            "population_assertions": assertions,
        }

    _, _, selected_index, amount, population_date, population_rank = selected
    assertions[selected_index]["selected"] = True
    return {
        "population": amount,
        "population_date": population_date,
        "population_rank": population_rank,
        "population_status": "selected_latest_dated_non_deprecated",
        "population_claim_count": len(claims),
        "population_assertions": assertions,
    }


def active_entity_claims(claims: list[Any]) -> list[Any]:
    return [
        claim
        for claim in claims
        if getattr(claim, "rank", "normal") != "deprecated"
        and claim_target(claim) is not None
    ]


def country_summary(claims: list[Any]) -> dict[str, Any]:
    statements = []
    active_statements = []
    today = datetime.now(timezone.utc)
    today_key = (today.year, today.month, today.day)
    for claim in claims:
        qid = claim_target_qid(claim)
        dates = claim_dates(claim)
        start = dates["P580"]
        end = dates["P582"]
        rank = str(getattr(claim, "rank", "normal"))
        statement = {
            "qid": qid,
            "rank": rank,
            "start_dates": [date["date"] for date in start],
            "end_dates": [date["date"] for date in end],
        }
        statements.append(statement)
        if qid is None or rank == "deprecated":
            continue

        is_current = claim_is_current(claim, today_key)
        if rank == "deprecated":
            is_current = False
        start_key = max((date["sort_key"] for date in start), default=(0, 0, 0))
        active_statements.append((is_current, rank == "preferred", start_key, statement))

    current_statements = [row for row in active_statements if row[0]]
    candidates = current_statements or active_statements
    selected = max(
        candidates,
        key=lambda row: (row[1], row[2], row[3]["qid"]),
        default=None,
    )
    return {
        "country_qid": selected[3]["qid"] if selected else None,
        "country_is_current": bool(current_statements),
        "current_country_qids": sorted({row[3]["qid"] for row in current_statements}),
        "country_claims": statements,
    }


def coordinate_summary(claims: list[Any]) -> dict[str, float | None]:
    candidates = []
    for claim in active_entity_claims(claims):
        coordinate = claim_target(claim)
        if not hasattr(coordinate, "lat") or not hasattr(coordinate, "lon"):
            continue
        candidates.append(
            (
                getattr(claim, "rank", "normal") == "preferred",
                float(coordinate.lat),
                float(coordinate.lon),
            )
        )
    selected = max(candidates, default=None)
    return {
        "latitude": selected[1] if selected else None,
        "longitude": selected[2] if selected else None,
    }


def administrative_units(
    claims: list[Any],
    as_of: tuple[int, int, int],
    country_qids: set[str],
) -> list[dict[str, Any]]:
    units = []
    for claim in claims:
        if not claim_is_current(claim, as_of):
            continue
        qid = claim_target_qid(claim)
        if qid is not None and qid not in country_qids:
            units.append({"qid": qid, "rank": str(getattr(claim, "rank", "normal"))})
    return units


def wikidata_label(
    pywikibot: Any, site: Any, qid: str | None, label_cache: dict[str, str | None]
) -> str | None:
    if qid is None:
        return None
    if qid not in label_cache:
        linked_item = pywikibot.ItemPage(site, qid)
        linked_item.get()
        label = linked_item.labels.get("ru")
        label_cache[qid] = label if isinstance(label, str) else None
    return label_cache[qid]


def get_wikidata_record(
    pywikibot: Any,
    site: Any,
    row: dict[str, str],
    wikipedia_page: dict[str, Any],
    label_cache: dict[str, str | None],
) -> dict[str, Any]:
    city_id = int(row["city_id"])
    wiki_title = row["wiki_title"]
    record: dict[str, Any] = {
        "city_id": city_id,
        "city_name": row["city_name"],
        "region_name": row.get("region_name", ""),
        "wiki_title": wiki_title,
        "wikipedia_title": wikipedia_page.get("title"),
        "wikipedia_url": wikipedia_page.get("url"),
        "wikipedia_summary": wikipedia_page.get("summary"),
        "wikidata_qid": None,
        "wikidata_url": None,
        "wikidata_label_ru": None,
        "wikidata_description_ru": None,
        "country_qid": None,
        "country_label_ru": None,
        "country_is_current": False,
        "latitude": None,
        "longitude": None,
        "population": None,
        "population_date": None,
        "population_rank": None,
        "population_status": None,
        "population_claim_count": 0,
        "population_assertions": [],
        "country_claims": [],
        "administrative_units": [],
        "identity_checks": {},
        "identity_verified": False,
        "retrieved_at": current_timestamp(),
        "source_license_note": (
            f"{WIKIPEDIA_SOURCE_LICENSE_NOTE} {WIKIDATA_SOURCE_LICENSE_NOTE}"
        ),
        "status": "error",
        "error_reason": None,
    }

    try:
        page = pywikibot.Page(site, wiki_title)
        if not page.exists():
            record.update(
                {
                    "status": "wikipedia_page_not_found",
                    "error_reason": f"Wikipedia page {wiki_title!r} does not exist.",
                }
            )
            return record

        item = pywikibot.ItemPage.fromPage(page)
        entity_data = item.get()
        if not isinstance(entity_data, dict):
            raise ValueError("Pywikibot returned a non-object Wikidata entity.")

        qid = item.title()
        label_ru = item.labels.get("ru")
        description_ru = item.descriptions.get("ru")
        claims = item.claims

        country_data = country_summary(claims.get("P17", []))
        country_qid = country_data["country_qid"]
        country_label = wikidata_label(pywikibot, item.site, country_qid, label_cache)
        today = datetime.now(timezone.utc)
        units = administrative_units(
            claims.get("P131", []),
            (today.year, today.month, today.day),
            set(country_data["current_country_qids"]),
        )
        for unit in units:
            unit["label_ru"] = wikidata_label(
                pywikibot, item.site, unit["qid"], label_cache
            )
        population_data = population_summary(claims.get("P1082", []))
        coordinate_data = coordinate_summary(claims.get("P625", []))

        is_city_description = isinstance(description_ru, str) and any(
            keyword in normalized_label(description_ru)
            for keyword in ("город", "столица", "населенный пункт")
        )
        identity_checks = {
            "linked_from_confirmed_wikipedia_page": True,
            "qid_format_valid": bool(re.fullmatch(r"Q\d+", qid)),
            "russian_label_matches_article": (
                isinstance(label_ru, str)
                and normalized_label(label_ru) == normalized_label(wiki_title)
            ),
            "description_identifies_city": is_city_description,
            "current_country_is_russia": (
                WIKIDATA_COUNTRY_RUSSIA_QID in country_data["current_country_qids"]
            ),
            "administrative_unit_context_present": bool(units),
        }
        identity_verified = all(
            identity_checks[key]
            for key in (
                "linked_from_confirmed_wikipedia_page",
                "qid_format_valid",
                "russian_label_matches_article",
                "description_identifies_city",
                "current_country_is_russia",
            )
        )
        record.update(
            {
                "wikidata_qid": qid,
                "wikidata_url": f"https://www.wikidata.org/wiki/{qid}",
                "wikidata_label_ru": label_ru,
                "wikidata_description_ru": description_ru,
                **country_data,
                "country_label_ru": country_label,
                **coordinate_data,
                **population_data,
                "administrative_units": units,
                "identity_checks": identity_checks,
                "identity_verified": identity_verified,
                "status": (
                    "ok" if identity_verified else "identity_review_required"
                ),
                "error_reason": (
                    None
                    if identity_verified
                    else "One or more identity checks require manual review."
                ),
                "retrieved_at": current_timestamp(),
            }
        )
    except pywikibot.exceptions.NoPageError as error:
        record.update(
            {
                "status": "wikipedia_page_not_found",
                "error_reason": str(error),
            }
        )
    except pywikibot.exceptions.NoWikibaseEntityError as error:
        record.update(
            {
                "status": "wikidata_item_not_found",
                "error_reason": str(error),
            }
        )
    except (
        pywikibot.exceptions.APIError,
        pywikibot.exceptions.ServerError,
        pywikibot.exceptions.ApiTimeoutError,
        pywikibot.exceptions.MaxlagTimeoutError,
        pywikibot.exceptions.ApiNotAvailableError,
    ) as error:
        record.update(
            {
                "status": "wikidata_api_error",
                "error_reason": f"{type(error).__name__}: {error}",
            }
        )
    except ValueError as error:
        record.update(
            {
                "status": "invalid_wikidata_response",
                "error_reason": str(error),
            }
        )
    return record


def json_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def build_stage_c() -> None:
    import pywikibot

    config = pywikibot.config
    config.family = "wikipedia"
    config.mylang = "ru"
    config.user_agent_description = WIKIDATA_USER_AGENT_DESCRIPTION
    config.minthrottle = max(float(config.minthrottle), REQUEST_DELAY_SECONDS)
    site = pywikibot.Site("ru", "wikipedia")

    pages_path = OUTPUT_DIR / "wikipedia_pages.json"
    with pages_path.open(encoding="utf-8") as pages_file:
        pages_payload = json.load(pages_file)
    wikipedia_pages = {
        row["wiki_title"]: row for row in pages_payload.get("pages", [])
    }
    if not wikipedia_pages:
        raise ValueError(f"No Wikipedia page results found in {pages_path}")

    mapping = read_mapping()
    source_cities = read_source_cities(DATABASE_PATH)
    source_cities_by_id = {
        int(city["city_id"]): city for city in source_cities
    }
    label_cache: dict[str, str | None] = {}
    records = []
    for row in mapping:
        source_city = source_cities_by_id.get(int(row["city_id"]))
        row_with_region = dict(row)
        row_with_region["region_name"] = (
            str(source_city["region_name"]) if source_city else ""
        )
        wikipedia_page = wikipedia_pages.get(row["wiki_title"])
        if wikipedia_page is None:
            record = {
                "city_id": int(row["city_id"]),
                "city_name": row["city_name"],
                "region_name": row_with_region["region_name"],
                "wiki_title": row["wiki_title"],
                "status": "wikipedia_result_missing",
                "error_reason": "No successful Wikipedia result is available.",
                "retrieved_at": current_timestamp(),
                "source_license_note": (
                    f"{WIKIPEDIA_SOURCE_LICENSE_NOTE} {WIKIDATA_SOURCE_LICENSE_NOTE}"
                ),
            }
        else:
            record = get_wikidata_record(
                pywikibot, site, row_with_region, wikipedia_page, label_cache
            )
        records.append(record)
        if record["status"] != "ok":
            append_api_error(
                API_ERRORS_PATH,
                record["city_id"],
                record["city_name"],
                record["wiki_title"],
                record["status"],
                record.get("error_reason") or "Wikidata collection failed.",
                "pywikibot",
            )
        time.sleep(REQUEST_DELAY_SECONDS)

    entities_path = OUTPUT_DIR / "wikidata_entities.json"
    with entities_path.open("w", encoding="utf-8", newline="\n") as entities_file:
        json.dump(
            {
                "generated_at": current_timestamp(),
                "language": "ru",
                "population_selection_rule": (
                    "Latest P585 date among numeric P1082 claims whose rank is not "
                    "deprecated; preferred rank breaks ties. Undated claims are retained "
                    "in the audit but never presented as current population."
                ),
                "entities": records,
            },
            entities_file,
            ensure_ascii=False,
            indent=2,
        )
        entities_file.write("\n")

    enriched_fields = [
        "city_id",
        "city_name",
        "region_name",
        "wiki_title",
        "wikipedia_title",
        "wikipedia_url",
        "wikipedia_summary",
        "wikidata_qid",
        "wikidata_url",
        "wikidata_label_ru",
        "wikidata_description_ru",
        "country_qid",
        "country_label_ru",
        "country_is_current",
        "latitude",
        "longitude",
        "population",
        "population_date",
        "population_rank",
        "population_status",
        "population_claim_count",
        "administrative_units",
        "identity_verified",
        "identity_checks",
        "retrieved_at",
        "source_license_note",
        "status",
        "error_reason",
    ]
    processed_dir = ROOT / "data" / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)
    enriched_path = processed_dir / "cities_enriched.csv"
    csv_records = [
        {
            field: json_cell(record.get(field))
            for field in enriched_fields
        }
        for record in records
    ]
    write_csv(enriched_path, enriched_fields, csv_records)
