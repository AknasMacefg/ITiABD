import json
import unicodedata
from typing import Any

import matplotlib
import pandas as pd

from .wikipedia_client import DATA_MART_PATH, ROOT, current_timestamp, write_csv


def build_stage_f() -> None:
    import matplotlib
    import pandas as pd

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    mart_path = DATA_MART_PATH
    if not mart_path.exists():
        fallback_path = ROOT.parent / "lab_3" / "data" / "processed" / "data_mart_web.csv"
        if fallback_path.exists():
            mart_path = fallback_path
        else:
            raise FileNotFoundError(
                f"Neither the lab III data mart nor its fallback exists: {DATA_MART_PATH}"
            )

    enriched_path = ROOT / "data" / "processed" / "cities_enriched.csv"
    if not enriched_path.exists():
        raise FileNotFoundError(f"Enriched city data is missing: {enriched_path}")

    mart = pd.read_csv(mart_path, encoding="utf-8-sig")
    cities = pd.read_csv(enriched_path, encoding="utf-8-sig")
    required_mart_columns = {"org_id", "city_name", "region_name"}
    required_city_columns = {
        "city_id",
        "city_name",
        "region_name",
        "wikidata_qid",
        "wikipedia_url",
        "country_qid",
        "latitude",
        "longitude",
        "population",
        "population_date",
        "identity_verified",
        "retrieved_at",
        "status",
    }
    if missing := required_mart_columns - set(mart.columns):
        raise ValueError(f"Lab III data mart is missing columns: {sorted(missing)}")
    if missing := required_city_columns - set(cities.columns):
        raise ValueError(f"Enriched city data is missing columns: {sorted(missing)}")
    if mart["org_id"].isna().any():
        raise ValueError("Lab III data mart contains organizations without org_id.")

    cities["city_id"] = pd.to_numeric(cities["city_id"], errors="coerce")
    if cities["city_id"].isna().any():
        raise ValueError("Enriched city data contains an invalid or missing city_id.")
    if cities["city_id"].duplicated().any():
        duplicates = cities.loc[cities["city_id"].duplicated(), "city_id"].tolist()
        raise ValueError(f"city_id must be unique in cities_enriched.csv: {duplicates}")

    def normalized_key(value: Any) -> str:
        if pd.isna(value):
            return ""
        return unicodedata.normalize("NFKC", str(value)).casefold().strip()

    mart["_city_key"] = mart["city_name"].map(normalized_key)
    mart["_region_key"] = mart["region_name"].map(normalized_key)
    cities["_city_key"] = cities["city_name"].map(normalized_key)
    cities["_region_key"] = cities["region_name"].map(normalized_key)
    original_mart_columns = [
        column for column in mart.columns if column not in {"_city_key", "_region_key"}
    ]

    city_join = cities[
        [
            "_city_key",
            "_region_key",
            "city_id",
            "wikidata_qid",
            "wikipedia_url",
            "latitude",
            "longitude",
            "population",
            "population_date",
            "country_qid",
            "identity_verified",
            "retrieved_at",
            "status",
        ]
    ].rename(
        columns={
            "identity_verified": "wikidata_identity_verified",
            "retrieved_at": "geographic_data_retrieved_at",
            "status": "wikidata_status",
        }
    )
    if city_join.duplicated(["_city_key", "_region_key"]).any():
        raise ValueError("City name + region is not unique in cities_enriched.csv.")

    mart_row_count = len(mart)
    original_org_ids = mart["org_id"].astype(str).tolist()
    merged = mart.merge(
        city_join,
        how="left",
        on=["_city_key", "_region_key"],
        validate="many_to_one",
        indicator="_city_join",
        sort=False,
    )
    if len(merged) != mart_row_count:
        raise AssertionError(
            f"LEFT JOIN changed row count: {mart_row_count} -> {len(merged)}"
        )
    if sorted(merged["org_id"].astype(str).tolist()) != sorted(original_org_ids):
        raise AssertionError("One or more organization IDs changed or disappeared.")

    enriched_by_name = {
        city_key: group
        for city_key, group in cities.groupby("_city_key", dropna=False)
    }
    source_pairs = mart[
        ["city_name", "region_name", "_city_key", "_region_key"]
    ].drop_duplicates()
    mapping_rows = []
    mapping_status_by_key: dict[tuple[str, str], str] = {}
    candidate_ids_by_key: dict[tuple[str, str], list[int]] = {}
    for city_name, region_name, city_key, region_key in source_pairs.itertuples(
        index=False, name=None
    ):
        pair_key = (city_key, region_key)
        candidates = enriched_by_name.get(city_key)
        candidate_ids = (
            sorted(int(value) for value in candidates["city_id"].tolist())
            if candidates is not None
            else []
        )
        exact = (
            candidates[candidates["_region_key"] == region_key]
            if candidates is not None
            else cities.iloc[0:0]
        )

        if len(exact) == 1:
            matched = exact.iloc[0]
            mapping_status = (
                "matched_using_region_context"
                if len(candidate_ids) > 1
                else "matched"
            )
            mapped_city_id = int(matched["city_id"])
            mapped_qid = matched["wikidata_qid"]
            mapped_url = matched["wikipedia_url"]
        elif len(exact) > 1:
            mapping_status = "ambiguous_unresolved"
            mapped_city_id = None
            mapped_qid = None
            mapped_url = None
        elif candidate_ids:
            mapping_status = "region_mismatch"
            mapped_city_id = None
            mapped_qid = None
            mapped_url = None
        else:
            mapping_status = "city_not_in_enriched_dataset"
            mapped_city_id = None
            mapped_qid = None
            mapped_url = None

        mapping_status_by_key[pair_key] = mapping_status
        candidate_ids_by_key[pair_key] = candidate_ids
        mapping_rows.append(
            {
                "city_name": city_name,
                "region_name": region_name,
                "city_id": mapped_city_id,
                "wikidata_qid": mapped_qid,
                "wikipedia_url": mapped_url,
                "mapping_status": mapping_status,
                "candidate_city_ids": json.dumps(candidate_ids),
            }
        )

    combined_keys = list(zip(merged["_city_key"], merged["_region_key"]))
    merged["city_mapping_status"] = [
        mapping_status_by_key[key] for key in combined_keys
    ]
    merged["candidate_city_ids"] = [
        json.dumps(candidate_ids_by_key[key]) for key in combined_keys
    ]

    latitude = pd.to_numeric(merged["latitude"], errors="coerce")
    longitude = pd.to_numeric(merged["longitude"], errors="coerce")
    population = pd.to_numeric(merged["population"], errors="coerce")
    identity_verified = (
        merged["wikidata_identity_verified"]
        .astype("string")
        .str.casefold()
        .eq("true")
        .fillna(False)
    )
    has_location_or_population = (
        (latitude.notna() & longitude.notna()) | population.notna()
    )
    merged["geographic_metadata_available"] = (
        merged["wikidata_qid"].notna()
        & identity_verified
        & has_location_or_population
    )

    def metadata_status(row: Any) -> str:
        if row["geographic_metadata_available"]:
            return "available"
        if row["_city_join"] == "both":
            return "matched_but_metadata_incomplete_or_unverified"
        return row["city_mapping_status"]

    merged["geographic_metadata_status"] = merged.apply(metadata_status, axis=1)

    output_fields = [
        *original_mart_columns,
    ] + [
        "city_id",
        "wikidata_qid",
        "wikipedia_url",
        "latitude",
        "longitude",
        "population",
        "population_date",
        "country_qid",
        "wikidata_identity_verified",
        "wikidata_status",
        "geographic_data_retrieved_at",
        "city_mapping_status",
        "candidate_city_ids",
        "geographic_metadata_available",
        "geographic_metadata_status",
    ]
    final_mart = merged[output_fields].copy()

    processed_dir = ROOT / "data" / "processed"
    processed_dir.mkdir(parents=True, exist_ok=True)
    final_path = processed_dir / "data_mart_final.csv"
    final_mart.to_csv(final_path, index=False, encoding="utf-8-sig")
    mapping_path = processed_dir / "city_wikidata_mapping.csv"
    pd.DataFrame(mapping_rows).to_csv(
        mapping_path, index=False, encoding="utf-8-sig"
    )

    metadata_fields = [
        "wikidata_qid",
        "wikipedia_url",
        "latitude",
        "longitude",
        "population",
        "population_date",
    ]
    missing_value_counts = {
        field: int(final_mart[field].isna().sum()) for field in metadata_fields
    }
    valid_qids = (
        cities["wikidata_qid"].notna()
        & cities["identity_verified"]
        .astype("string")
        .str.casefold()
        .eq("true")
        .fillna(False)
    )
    extraction_times = pd.to_datetime(
        cities["retrieved_at"], errors="coerce", utc=True
    ).dropna()
    ambiguous_names = int(
        sum(
            group["city_id"].nunique() > 1
            for _, group in cities.groupby("_city_key", dropna=False)
        )
    )
    mapping_status_counts = {
        str(key): int(value)
        for key, value in pd.Series(
            [row["mapping_status"] for row in mapping_rows], dtype="string"
        ).value_counts(dropna=False).items()
    }
    report = {
        "generated_at": current_timestamp(),
        "source_data_mart": str(mart_path.relative_to(ROOT))
        if mart_path.is_relative_to(ROOT)
        else str(mart_path),
        "source_enriched_cities": str(enriched_path.relative_to(ROOT)),
        "join": {
            "type": "LEFT JOIN",
            "keys": ["normalized city_name", "normalized region_name"],
            "validation": "many_to_one",
            "source_rows": mart_row_count,
            "result_rows": len(final_mart),
            "organizations_retained": len(final_mart),
            "organization_ids_preserved": sorted(final_mart["org_id"].astype(str))
            == sorted(original_org_ids),
            "unique_city_id_count": int(cities["city_id"].nunique()),
            "city_id_unique": bool(cities["city_id"].is_unique),
        },
        "quality": {
            "cities_with_confirmed_qid": int(cities.loc[valid_qids, "city_id"].nunique()),
            "enriched_cities": int(len(cities)),
            "organizations_with_confirmed_geographic_metadata": int(
                final_mart["geographic_metadata_available"].sum()
            ),
            "enriched_record_share": (
                float(final_mart["geographic_metadata_available"].mean())
                if len(final_mart)
                else 0.0
            ),
            "missing_value_counts": missing_value_counts,
            "missing_metadata_cells_total": int(sum(missing_value_counts.values())),
            "ambiguous_city_names_resolved_by_region": int(
                mapping_status_counts.get("matched_using_region_context", 0)
            ),
            "ambiguous_city_names_in_enriched_data": ambiguous_names,
            "unresolved_ambiguous_mappings": int(
                mapping_status_counts.get("ambiguous_unresolved", 0)
            ),
            "region_mismatches": int(
                mapping_status_counts.get("region_mismatch", 0)
            ),
            "cities_not_in_enriched_data": int(
                mapping_status_counts.get("city_not_in_enriched_dataset", 0)
            ),
            "mapping_status_counts": mapping_status_counts,
            "extraction_timestamp_min": (
                extraction_times.min().isoformat() if not extraction_times.empty else None
            ),
            "extraction_timestamp_max": (
                extraction_times.max().isoformat() if not extraction_times.empty else None
            ),
        },
        "interpretation_note": (
            "The charts describe organization counts and metadata availability; "
            "they do not imply a causal relationship."
        ),
    }
    report_path = ROOT / "results" / "data_quality_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    results_dir = report_path.parent
    with report_path.open("w", encoding="utf-8", newline="\n") as report_file:
        json.dump(report, report_file, ensure_ascii=False, indent=2)
        report_file.write("\n")

    quality_rows = [
        {
            "metric": "cities_with_confirmed_qid",
            "value": report["quality"]["cities_with_confirmed_qid"],
            "details": f"of {report['quality']['enriched_cities']} enriched cities",
        },
        {
            "metric": "enriched_record_share",
            "value": report["quality"]["enriched_record_share"],
            "details": (
                f"{report['quality']['organizations_with_confirmed_geographic_metadata']} "
                f"of {mart_row_count} organizations have confirmed geographic metadata"
            ),
        },
        {
            "metric": "missing_metadata_cells_total",
            "value": report["quality"]["missing_metadata_cells_total"],
            "details": "across the reported geographic fields",
        },
        {
            "metric": "region_mismatches",
            "value": report["quality"]["region_mismatches"],
            "details": "unmatched city names where candidate regions differed",
        },
        {
            "metric": "unresolved_ambiguous_mappings",
            "value": report["quality"]["unresolved_ambiguous_mappings"],
            "details": "city and region did not resolve to exactly one enriched city",
        },
        {
            "metric": "extraction_timestamp_min",
            "value": report["quality"]["extraction_timestamp_min"] or "",
            "details": "earliest city retrieval timestamp",
        },
        {
            "metric": "extraction_timestamp_max",
            "value": report["quality"]["extraction_timestamp_max"] or "",
            "details": "latest city retrieval timestamp",
        },
    ]
    quality_rows.extend(
        {
            "metric": f"missing_{field}",
            "value": count,
            "details": "missing cells in data_mart_final.csv",
        }
        for field, count in missing_value_counts.items()
    )
    write_csv(
        results_dir / "quality_report.csv",
        ["metric", "value", "details"],
        quality_rows,
    )

    organization_counts = (
        final_mart.assign(
            city_label=final_mart["city_name"].fillna("(unknown)")
            + " — "
            + final_mart["region_name"].fillna("(unknown)")
        )
        .groupby("city_label", dropna=False)
        .size()
        .sort_values(ascending=False)
    )
    figure, axis = plt.subplots(figsize=(10, 5))
    organization_counts.plot(kind="bar", ax=axis, color="#4472C4")
    axis.set_title("Organizations by city")
    axis.set_xlabel("City and region")
    axis.set_ylabel("Organization count")
    axis.tick_params(axis="x", labelrotation=35)
    figure.tight_layout()
    figure.savefig(results_dir / "cities_chart.png", dpi=150)
    plt.close(figure)

    availability_counts = (
        final_mart.assign(
            city_label=final_mart["city_name"].fillna("(unknown)")
            + " — "
            + final_mart["region_name"].fillna("(unknown)")
        )
        .groupby("city_label", dropna=False)["geographic_metadata_available"]
        .agg(metadata_available="sum", metadata_unavailable=lambda values: len(values) - values.sum())
    )
    figure, axis = plt.subplots(figsize=(10, 5))
    positions = list(range(len(availability_counts)))
    bar_width = 0.38
    axis.bar(
        [position - bar_width / 2 for position in positions],
        availability_counts["metadata_available"],
        bar_width,
        label="Metadata available",
        color="#70AD47",
    )
    axis.bar(
        [position + bar_width / 2 for position in positions],
        availability_counts["metadata_unavailable"],
        bar_width,
        label="Metadata unavailable",
        color="#A5A5A5",
    )
    axis.set_xticks(positions, availability_counts.index)
    axis.set_title("Organizations by city and metadata availability")
    axis.set_xlabel("City and region")
    axis.set_ylabel("Organization count")
    axis.tick_params(axis="x", labelrotation=35)
    axis.legend()
    figure.tight_layout()
    figure.savefig(results_dir / "metadata_coverage.png", dpi=150)
    plt.close(figure)
