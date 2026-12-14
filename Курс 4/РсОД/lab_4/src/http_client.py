import csv
import hashlib
import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

import requests
from requests.structures import CaseInsensitiveDict

from .wikipedia_client import OUTPUT_DIR, ROOT, current_timestamp, write_csv


USER_AGENT = "ITiABD-Lab4/1.0 (https://github.com/AknasMacefg/ITiABD)"
WIKIMEDIA_MIN_INTERVAL_SECONDS = 1.0
MAX_ATTEMPTS = 3
RETRY_STATUS_CODES = {429, 500, 503}
RESPONSE_CACHE_TTL = timedelta(hours=24)
RESPONSE_CACHE_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "cache" / "http_api_responses.json"
)
NETWORK_LOG_FIELDS = [
    "timestamp",
    "url",
    "status_code",
    "attempt",
    "elapsed_ms",
    "wait_seconds",
    "via_proxy",
    "result",
]
RATE_INTERVAL_LOG_FIELDS = [
    "timestamp",
    "url",
    "interval_seconds",
    "wait_seconds",
]

_WIKIMEDIA_REQUEST_LOCK = threading.Lock()
_LAST_WIKIMEDIA_REQUEST: float | None = None
_RESPONSE_CACHE_LOCK = threading.Lock()
_RESPONSE_CACHE: dict[str, dict[str, Any]] | None = None


def create_session(
    user_agent: str = USER_AGENT,
    extra_headers: dict[str, str] | None = None,
) -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": user_agent,
            "Accept": "application/json",
        }
    )
    if extra_headers:
        session.headers.update(extra_headers)
    return session


def _append_network_log(
    log_path: Path,
    *,
    url: str,
    status_code: int | None,
    attempt: int,
    elapsed_ms: float,
    wait_seconds: float,
    via_proxy: bool,
    result: str,
    timestamp: datetime | None = None,
) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not log_path.exists() or log_path.stat().st_size == 0
    with log_path.open("a", encoding="utf-8-sig", newline="") as log_file:
        writer = csv.DictWriter(log_file, fieldnames=NETWORK_LOG_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(
            {
                "timestamp": (timestamp or datetime.now(timezone.utc)).isoformat(),
                "url": url,
                "status_code": status_code if status_code is not None else "",
                "attempt": attempt,
                "elapsed_ms": round(elapsed_ms, 2),
                "wait_seconds": round(wait_seconds, 3),
                "via_proxy": str(via_proxy).lower(),
                "result": result,
            }
        )


def _is_wikimedia_action_api(url: str) -> bool:
    parsed_url = urlparse(url)
    host = (parsed_url.hostname or "").lower()
    return (
        (host == "www.wikidata.org" or host.endswith(".wikipedia.org"))
        and parsed_url.path.rstrip("/") == "/w/api.php"
    )


def _load_response_cache() -> dict[str, dict[str, Any]]:
    global _RESPONSE_CACHE
    with _RESPONSE_CACHE_LOCK:
        if _RESPONSE_CACHE is None:
            if RESPONSE_CACHE_PATH.exists():
                with RESPONSE_CACHE_PATH.open(encoding="utf-8") as cache_file:
                    cache = json.load(cache_file)
                if not isinstance(cache, dict):
                    raise ValueError(
                        f"Wikimedia response cache must be a JSON object: "
                        f"{RESPONSE_CACHE_PATH}"
                    )
                _RESPONSE_CACHE = cache
            else:
                _RESPONSE_CACHE = {}
        return _RESPONSE_CACHE


def _cache_key(prepared_request: requests.PreparedRequest) -> str:
    cache_material = json.dumps(
        {
            "url": prepared_request.url,
            "accept": prepared_request.headers.get("Accept"),
            "user_agent": prepared_request.headers.get("User-Agent"),
        },
        sort_keys=True,
    )
    return hashlib.sha256(cache_material.encode("utf-8")).hexdigest()


def _cached_response(
    prepared_request: requests.PreparedRequest,
) -> requests.Response | None:
    cache = _load_response_cache()
    entry = cache.get(_cache_key(prepared_request))
    if entry is None:
        return None

    retrieved_at = datetime.fromisoformat(entry["retrieved_at"])
    age = datetime.now(timezone.utc) - retrieved_at
    if age < timedelta(0) or age >= RESPONSE_CACHE_TTL:
        return None

    response = requests.Response()
    response.status_code = int(entry["status_code"])
    response._content = str(entry["body"]).encode("utf-8")
    response.url = str(entry["url"])
    response.headers = CaseInsensitiveDict(entry["headers"])
    response.encoding = entry.get("encoding")
    response.reason = entry.get("reason")
    response.request = prepared_request
    response.elapsed = timedelta(0)
    return response


def _store_response(
    prepared_request: requests.PreparedRequest, response: requests.Response
) -> None:
    cache = _load_response_cache()
    cache[_cache_key(prepared_request)] = {
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "status_code": response.status_code,
        "body": response.text,
        "url": response.url,
        "headers": {
            name: response.headers[name]
            for name in ("Content-Type", "Date", "ETag")
            if name in response.headers
        },
        "encoding": response.encoding,
        "reason": response.reason,
    }
    RESPONSE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = RESPONSE_CACHE_PATH.with_suffix(".tmp")
    with temporary_path.open("w", encoding="utf-8", newline="\n") as cache_file:
        json.dump(cache, cache_file, ensure_ascii=False, indent=2)
        cache_file.write("\n")
    temporary_path.replace(RESPONSE_CACHE_PATH)


def _before_wikimedia_request(
    url: str,
    *,
    minimum_interval: float,
    log_path: Path,
    logger: logging.Logger,
) -> tuple[float, datetime]:
    global _LAST_WIKIMEDIA_REQUEST
    with _WIKIMEDIA_REQUEST_LOCK:
        now = time.monotonic()
        wait_seconds = (
            0.0
            if _LAST_WIKIMEDIA_REQUEST is None
            else max(
                0.0,
                minimum_interval - (now - _LAST_WIKIMEDIA_REQUEST),
            )
        )
        if wait_seconds:
            time.sleep(wait_seconds)

        started_monotonic = time.monotonic()
        started_at = datetime.now(timezone.utc)
        interval = (
            None
            if _LAST_WIKIMEDIA_REQUEST is None
            else started_monotonic - _LAST_WIKIMEDIA_REQUEST
        )
        _LAST_WIKIMEDIA_REQUEST = started_monotonic

    if interval is not None:
        interval_log_path = log_path.with_name("request_intervals.csv")
        interval_log_path.parent.mkdir(parents=True, exist_ok=True)
        write_header = (
            not interval_log_path.exists() or interval_log_path.stat().st_size == 0
        )
        with interval_log_path.open(
            "a", encoding="utf-8-sig", newline=""
        ) as interval_file:
            writer = csv.DictWriter(
                interval_file, fieldnames=RATE_INTERVAL_LOG_FIELDS
            )
            if write_header:
                writer.writeheader()
            writer.writerow(
                {
                    "timestamp": started_at.isoformat(),
                    "url": url,
                    "interval_seconds": round(interval, 3),
                    "wait_seconds": round(wait_seconds, 3),
                }
            )
        logger.info(
            "Wikimedia request interval=%.3fs wait=%.3fs url=%s",
            interval,
            wait_seconds,
            url,
        )
    return wait_seconds, started_at


def _retry_after_seconds(value: str | None) -> float | None:
    if value is None:
        return None
    if re.fullmatch(r"\s*\d+\s*", value):
        return float(value.strip())
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def _backoff_seconds(attempt: int, base: float, cap: float) -> float:
    return min(cap, base * (2 ** (attempt - 1)))


def get(
    session: requests.Session,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 15.0,
    maxlag: int | None = None,
    proxies: dict[str, str] | None = None,
    log_path: Path,
    logger: logging.Logger | None = None,
    max_attempts: int = 1,
    retry_timeouts: bool = False,
    retry_status_codes: set[int] | None = None,
    backoff_base_seconds: float = 0.5,
    backoff_cap_seconds: float = 5.0,
    minimum_wikimedia_interval: float = WIKIMEDIA_MIN_INTERVAL_SECONDS,
) -> requests.Response:
    if not 1 <= max_attempts <= MAX_ATTEMPTS:
        raise ValueError(f"max_attempts must be between 1 and {MAX_ATTEMPTS}.")
    if backoff_base_seconds < 0 or backoff_cap_seconds < 0:
        raise ValueError("Backoff values must be non-negative.")
    if minimum_wikimedia_interval < 0:
        raise ValueError("minimum_wikimedia_interval must be non-negative.")

    request_params = dict(params or {})
    if maxlag is not None:
        parsed_url = urlparse(url)
        host = (parsed_url.hostname or "").lower()
        is_wikimedia_host = (
            host in {"wikidata.org", "www.wikidata.org"}
            or host.endswith(".wikipedia.org")
        )
        if not is_wikimedia_host:
            raise ValueError("maxlag is only supported for Wikimedia Action API URLs.")
        if parsed_url.path.rstrip("/") != "/w/api.php":
            raise ValueError("maxlag requires a Wikimedia Action API endpoint.")
        request_params.setdefault("maxlag", maxlag)

    request_logger = logger or logging.getLogger(__name__)
    prepared_request = session.prepare_request(
        requests.Request("GET", url, params=request_params, headers=headers)
    )
    for header_name, header_value in prepared_request.headers.items():
        try:
            header_name.encode("ascii")
            header_value.encode("latin-1")
        except UnicodeEncodeError as error:
            raise ValueError(
                f"HTTP header {header_name!r} contains characters not supported "
                "by HTTP/1.1."
            ) from error
    settings = session.merge_environment_settings(
        prepared_request.url,
        proxies or {},
        stream=None,
        verify=None,
        cert=None,
    )
    uses_proxy = bool(settings["proxies"])
    is_wikimedia_request = _is_wikimedia_action_api(prepared_request.url)
    started = time.perf_counter()
    if is_wikimedia_request and not uses_proxy:
        cached_response = _cached_response(prepared_request)
        if cached_response is not None:
            _append_network_log(
                log_path,
                url=cached_response.url,
                status_code=cached_response.status_code,
                attempt=0,
                elapsed_ms=0,
                wait_seconds=0,
                via_proxy=False,
                result="cache_hit",
            )
            request_logger.info("Wikimedia cache hit url=%s", cached_response.url)
            return cached_response

    request_wait_seconds = 0.0
    scheduled_wait_seconds = 0.0
    statuses_to_retry = (
        RETRY_STATUS_CODES if retry_status_codes is None else retry_status_codes
    )
    for attempt in range(1, max_attempts + 1):
        if scheduled_wait_seconds:
            time.sleep(scheduled_wait_seconds)
            request_wait_seconds += scheduled_wait_seconds
        request_timestamp = datetime.now(timezone.utc)
        if is_wikimedia_request and not uses_proxy:
            rate_wait, request_timestamp = _before_wikimedia_request(
                prepared_request.url,
                minimum_interval=minimum_wikimedia_interval,
                log_path=log_path,
                logger=request_logger,
            )
            request_wait_seconds += rate_wait
        started = time.perf_counter()
        try:
            response = session.send(
                prepared_request,
                timeout=timeout,
                **settings,
            )
        except requests.Timeout as error:
            elapsed_ms = (time.perf_counter() - started) * 1000
            should_retry = retry_timeouts and attempt < max_attempts
            _append_network_log(
                log_path,
                url=prepared_request.url,
                status_code=None,
                attempt=attempt,
                elapsed_ms=elapsed_ms,
                wait_seconds=request_wait_seconds,
                via_proxy=uses_proxy,
                result=f"timeout:{type(error).__name__}",
                timestamp=request_timestamp,
            )
            request_logger.warning(
                "GET timeout attempt=%s/%s elapsed_ms=%.2f url=%s",
                attempt,
                max_attempts,
                elapsed_ms,
                prepared_request.url,
            )
            if not should_retry:
                raise
            scheduled_wait_seconds = _backoff_seconds(
                attempt, backoff_base_seconds, backoff_cap_seconds
            )
            request_wait_seconds = 0.0
            continue
        except requests.RequestException as error:
            elapsed_ms = (time.perf_counter() - started) * 1000
            _append_network_log(
                log_path,
                url=prepared_request.url,
                status_code=None,
                attempt=attempt,
                elapsed_ms=elapsed_ms,
                wait_seconds=request_wait_seconds,
                via_proxy=uses_proxy,
                result=f"request_error:{type(error).__name__}",
                timestamp=request_timestamp,
            )
            request_logger.exception(
                "GET failed url=%s elapsed_ms=%.2f error=%s",
                prepared_request.url,
                elapsed_ms,
                type(error).__name__,
            )
            raise

        elapsed_ms = response.elapsed.total_seconds() * 1000
        should_retry = response.status_code in statuses_to_retry and attempt < max_attempts
        result = (
            f"retry_http_{response.status_code}"
            if should_retry
            else "ok"
            if response.ok
            else f"http_error:{response.status_code}"
        )
        _append_network_log(
            log_path,
            url=response.url,
            status_code=response.status_code,
            attempt=attempt,
            elapsed_ms=elapsed_ms,
            wait_seconds=request_wait_seconds,
            via_proxy=uses_proxy,
            result=result,
            timestamp=request_timestamp,
        )
        request_logger.info(
            "GET status=%s attempt=%s/%s elapsed_ms=%.2f url=%s",
            response.status_code,
            attempt,
            max_attempts,
            elapsed_ms,
            response.url,
        )
        if not should_retry:
            if is_wikimedia_request and response.ok and not uses_proxy:
                _store_response(prepared_request, response)
            return response

        retry_after = _retry_after_seconds(response.headers.get("Retry-After"))
        scheduled_wait_seconds = (
            retry_after
            if retry_after is not None
            else _backoff_seconds(
                attempt, backoff_base_seconds, backoff_cap_seconds
            )
        )
        request_wait_seconds = 0.0
        request_logger.warning(
            "GET retry status=%s wait_seconds=%.3f attempt=%s/%s url=%s",
            response.status_code,
            scheduled_wait_seconds,
            attempt,
            max_attempts,
            response.url,
        )

    return response



def build_stage_d() -> None:
    import logging
    import requests


    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    control_log_path = results_dir / "network_log.csv"
    session = create_session(
        extra_headers={"X-Student-Group": "ID23-1"}
    )

    wikidata_response = get(
        session,
        "https://www.wikidata.org/w/api.php",
        params={
            "action": "wbgetentities",
            "ids": "Q649",
            "props": "labels|descriptions",
            "languages": "ru",
            "format": "json",
        },
        maxlag=5,
        timeout=20.0,
        log_path=control_log_path,
    )
    wikidata_response.raise_for_status()
    try:
        wikidata_payload = wikidata_response.json()
    except requests.exceptions.JSONDecodeError as error:
        raise ValueError("Wikidata control response was not valid JSON.") from error

    entity = wikidata_payload.get("entities", {}).get("Q649")
    if not isinstance(entity, dict) or "missing" in entity:
        raise ValueError("Wikidata control response does not contain entity Q649.")
    api_label = entity.get("labels", {}).get("ru", {}).get("value")
    api_description = entity.get("descriptions", {}).get("ru", {}).get("value")

    entities_path = OUTPUT_DIR / "wikidata_entities.json"
    with entities_path.open(encoding="utf-8") as entities_file:
        entities_payload = json.load(entities_file)
    pywikibot_moscow = next(
        (
            row
            for row in entities_payload.get("entities", [])
            if row.get("wikidata_qid") == "Q649"
        ),
        None,
    )
    if pywikibot_moscow is None:
        raise ValueError(f"Pywikibot record for Q649 is missing from {entities_path}.")

    control_output = {
        "retrieved_at": current_timestamp(),
        "url": wikidata_response.url,
        "http_status": wikidata_response.status_code,
        "response_headers": {
            name: wikidata_response.headers.get(name)
            for name in (
                "Content-Type",
                "Date",
                "ETag",
                "Retry-After",
                "X-Request-Id",
            )
            if wikidata_response.headers.get(name) is not None
        },
        "wikidata_api": {
            "qid": "Q649",
            "label_ru": api_label,
            "description_ru": api_description,
        },
        "pywikibot": {
            "qid": pywikibot_moscow["wikidata_qid"],
            "label_ru": pywikibot_moscow["wikidata_label_ru"],
            "description_ru": pywikibot_moscow["wikidata_description_ru"],
        },
        "comparison": {
            "label_matches": (
                api_label == pywikibot_moscow["wikidata_label_ru"]
            ),
            "description_matches": (
                api_description == pywikibot_moscow["wikidata_description_ru"]
            ),
        },
        "json": wikidata_payload,
    }

    local_checks = []
    for path in ("/ok", "/headers"):
        local_response = get(
            session,
            f"http://127.0.0.1:8766{path}",
            timeout=5.0,
            log_path=control_log_path,
        )
        local_response.raise_for_status()
        try:
            local_payload = local_response.json()
        except requests.exceptions.JSONDecodeError as error:
            raise ValueError(f"Local endpoint {path} returned invalid JSON.") from error

        check = {"path": path, "http_status": local_response.status_code}
        if path == "/headers":
            received_headers = local_payload.get("headers", {})
            check.update(
                {
                    "user_agent": received_headers.get("User-Agent"),
                    "accept": received_headers.get("Accept"),
                    "student_group": received_headers.get("X-Student-Group"),
                    "user_agent_matches": (
                        received_headers.get("User-Agent") == USER_AGENT
                    ),
                    "student_group_matches": (
                        received_headers.get("X-Student-Group") == "ID23-1"
                    ),
                }
            )
            if not check["user_agent_matches"] or not check["student_group_matches"]:
                raise ValueError(
                    "Local /headers endpoint did not receive the expected request headers."
                )
        local_checks.append(check)

    control_path = results_dir / "wikidata_q649_control.json"
    with control_path.open("w", encoding="utf-8", newline="\n") as control_file:
        json.dump(control_output, control_file, ensure_ascii=False, indent=2)
        control_file.write("\n")

    local_path = results_dir / "local_header_checks.json"
    with local_path.open("w", encoding="utf-8", newline="\n") as local_file:
        json.dump(local_checks, local_file, ensure_ascii=False, indent=2)
        local_file.write("\n")


def build_stage_e() -> None:
    import logging
    import requests


    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    results_dir = ROOT / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    network_log_path = results_dir / "network_log.csv"
    session = create_session(extra_headers={"X-Student-Group": "ID23-1"})
    experiment_results: list[dict[str, Any]] = []

    def request_local(
        name: str,
        path: str,
        *,
        timeout: float = 5.0,
        max_attempts: int = 3,
        retry_timeouts: bool = False,
        proxies: dict[str, str] | None = None,
    ) -> requests.Response | None:
        try:
            response = get(
                session,
                f"http://127.0.0.1:8766{path}",
                timeout=timeout,
                log_path=network_log_path,
                max_attempts=max_attempts,
                retry_timeouts=retry_timeouts,
                backoff_base_seconds=0.25,
                backoff_cap_seconds=1.0,
                proxies=proxies,
            )
        except requests.Timeout as error:
            experiment_results.append(
                {
                    "name": name,
                    "path": path,
                    "status_code": None,
                    "result": "timeout",
                    "error": f"{type(error).__name__}: {error}",
                    "attempts": max_attempts,
                    "via_proxy": proxies is not None,
                }
            )
            return None

        try:
            response_json = response.json()
        except requests.exceptions.JSONDecodeError as error:
            raise ValueError(f"{path} returned invalid JSON.") from error
        experiment_results.append(
            {
                "name": name,
                "path": path,
                "status_code": response.status_code,
                "result": response_json,
                "attempts": max(
                    (
                        int(row["attempt"])
                        for row in _read_network_log_rows(network_log_path)
                        if row["url"].startswith(response.url.rsplit(path, 1)[0])
                        and path in row["url"]
                    ),
                    default=1,
                ),
                "via_proxy": proxies is not None,
                "proxy_header": response.headers.get("X-Lab-Proxy"),
            }
        )
        return response

    try:
        limited_response = request_local("retry_after_429", "/limited")
        limited_attempts = [
            row
            for row in _read_network_log_rows(network_log_path)
            if "/limited" in row["url"] and row["attempt"] in {"1", "2", "3"}
        ]
        if (
            limited_response is None
            or limited_response.status_code != 200
            or [row["status_code"] for row in limited_attempts[-2:]] != ["429", "200"]
            or float(limited_attempts[-1]["wait_seconds"]) < 2.0
        ):
            raise AssertionError(
                "The /limited request did not honor Retry-After: 2 and recover."
            )

        unavailable_response = request_local("bounded_503_backoff", "/unavailable")
        if unavailable_response is None or unavailable_response.status_code != 503:
            raise AssertionError("The /unavailable 503 retry limit was not exercised.")

        forbidden_response = request_local("forbidden_no_retry", "/forbidden")
        missing_response = request_local("missing_no_retry", "/missing")
        if (
            forbidden_response is None
            or forbidden_response.status_code != 403
            or missing_response is None
            or missing_response.status_code != 404
        ):
            raise AssertionError("The /forbidden or /missing response was unexpected.")

        slow_response = request_local(
            "bounded_timeout",
            "/slow",
            timeout=0.25,
            retry_timeouts=True,
        )
        if slow_response is not None:
            raise AssertionError("The /slow endpoint unexpectedly avoided timeout.")

        direct_response = request_local("direct_ok", "/ok")
        proxied_response = request_local(
            "proxied_ok",
            "/ok",
            proxies={"http": "http://127.0.0.1:8877"},
        )
        if direct_response is None or proxied_response is None:
            raise AssertionError("Direct or proxied /ok request failed.")
        if (
            direct_response.status_code != proxied_response.status_code
            or direct_response.json() != proxied_response.json()
            or proxied_response.headers.get("X-Lab-Proxy") != "passed"
        ):
            raise AssertionError("Direct and proxy responses did not match expectations.")
    finally:
        session.close()

    decisions = [
        {
            "status": "200",
            "decision": "continue",
            "retry_limit": 0,
            "delay_rule": "none",
            "rationale": "Successful response; process the returned data.",
        },
        {
            "status": "400",
            "decision": "abort",
            "retry_limit": 0,
            "delay_rule": "none",
            "rationale": "Correct request parameters; automatic retry repeats the same error.",
        },
        {
            "status": "403",
            "decision": "abort",
            "retry_limit": 0,
            "delay_rule": "none",
            "rationale": "Check client/policy; do not disguise the client or rotate IPs/proxies.",
        },
        {
            "status": "404",
            "decision": "abort",
            "retry_limit": 0,
            "delay_rule": "none",
            "rationale": "Resource is absent; record the missing result.",
        },
        {
            "status": "429",
            "decision": "retry",
            "retry_limit": 3,
            "delay_rule": "Honor Retry-After seconds/date; otherwise capped exponential backoff.",
            "rationale": "Reduce request pressure and stop after the bounded attempt count.",
        },
        {
            "status": "500",
            "decision": "retry",
            "retry_limit": 3,
            "delay_rule": "Capped exponential backoff.",
            "rationale": "Transient server failure; stop after the bounded attempt count.",
        },
        {
            "status": "503",
            "decision": "retry",
            "retry_limit": 3,
            "delay_rule": "Honor Retry-After when valid; otherwise capped exponential backoff.",
            "rationale": "Temporary service unavailability; stop after the bounded attempt count.",
        },
        {
            "status": "timeout",
            "decision": "retry",
            "retry_limit": 3,
            "delay_rule": "Capped exponential backoff, then abort.",
            "rationale": "Retry only a bounded number of times; surface the final timeout.",
        },
    ]
    write_csv(
        results_dir / "stage_e_decisions.csv",
        ["status", "decision", "retry_limit", "delay_rule", "rationale"],
        decisions,
    )
    with (results_dir / "stage_e_experiments.json").open(
        "w", encoding="utf-8", newline="\n"
    ) as experiment_file:
        json.dump(
            {
                "generated_at": current_timestamp(),
                "retry_policy": {
                    "maximum_attempts": 3,
                    "retry_statuses": [429, 500, 503],
                    "timeout_retries": "enabled for local /slow demonstration",
                    "fallback_backoff": "capped exponential",
                    "forbidden_status_policy": (
                        "No retries, client disguise, proxy rotation, or IP changes."
                    ),
                },
                "proxy_comparison": {
                    "purpose": (
                        "Demonstrate routing through the permitted local training proxy."
                    ),
                    "not_authorized_for_access_control_bypass": True,
                },
                "experiments": experiment_results,
            },
            experiment_file,
            ensure_ascii=False,
            indent=2,
        )
        experiment_file.write("\n")


def _read_network_log_rows(log_path: Path) -> list[dict[str, str]]:
    if not log_path.exists():
        return []
    with log_path.open(encoding="utf-8-sig", newline="") as log_file:
        return list(csv.DictReader(log_file))
