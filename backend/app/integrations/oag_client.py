"""Official OAG API client (Flight Info, Connections, Master Data) with caching & quota protection."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from app.core.config import get_settings
from app.integrations.redis_cache import cache_manager
from app.monitoring.metrics import metrics_recorder

_DEFAULT_HTTPX_CLIENT_CLS = httpx.Client

logger = logging.getLogger(__name__)

_PLACEHOLDER_PREFIXES = ("your_oag_", "changeme", "<")


def _is_valid_key(key: str) -> bool:
    clean = (key or "").strip()
    if not clean or len(clean) < 8:
        return False
    return not any(clean.lower().startswith(p) for p in _PLACEHOLDER_PREFIXES)


def _combine_oag_datetime(date_str: str | None, time_str: str | None) -> str:
    """Convert OAG date ('YYYY-MM-DD') and time ('HHMM' or 'HH:MM') into ISO-8601 UTC."""
    d = (date_str or datetime.now(timezone.utc).strftime("%Y-%m-%d")).strip()
    t = (time_str or "0000").strip().replace(":", "")
    if len(t) >= 4 and t[:4].isdigit():
        hh, mm = int(t[:2]), int(t[2:4])
        try:
            dt = datetime.fromisoformat(d[:10]).replace(
                hour=hh % 24, minute=mm % 60, tzinfo=timezone.utc
            )
            return dt.isoformat()
        except ValueError:
            pass
    return datetime.now(timezone.utc).isoformat()


class OAGClient:
    """Backend-only client for OAG Flight Info, Connections, and Master Data APIs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._call_timestamps: list[float] = []
        self._pooled_client: httpx.Client | None = None
        self.total_api_calls = 0
        self.cache_hits = 0
        self.errors = 0
        self.last_error: str | None = None
        self.active_key_slot: dict[str, str] = {
            "flight_info": "primary",
            "connections": "primary",
            "master_data": "primary",
        }

    def _keys_for(self, service: str) -> tuple[str, str]:
        s = get_settings()
        if service == "flight_info":
            return s.OAG_FLIGHT_INFO_API_KEY.strip(), s.OAG_FLIGHT_INFO_SECONDARY_KEY.strip()
        if service == "connections":
            return s.OAG_CONNECTIONS_API_KEY.strip(), s.OAG_CONNECTIONS_SECONDARY_KEY.strip()
        if service == "master_data":
            return s.OAG_MASTER_DATA_API_KEY.strip(), s.OAG_MASTER_DATA_SECONDARY_KEY.strip()
        return "", ""

    def is_service_ready(self, service: str) -> bool:
        s = get_settings()
        if not s.OAG_ENABLED:
            return False
        primary, secondary = self._keys_for(service)
        return _is_valid_key(primary) or _is_valid_key(secondary)

    def _acquire_quota(self) -> None:
        s = get_settings()
        now = time.time()
        with self._lock:
            self._call_timestamps = [ts for ts in self._call_timestamps if now - ts < 60.0]
            if len(self._call_timestamps) >= s.OAG_MAX_CALLS_PER_MINUTE:
                raise RuntimeError(
                    f"OAG free-tier quota guard reached ({s.OAG_MAX_CALLS_PER_MINUTE} calls/min)."
                )
            self._call_timestamps.append(now)

    def _get_json(
        self,
        *,
        service: str,
        path: str,
        params: dict[str, Any],
        cache_key: str,
        ttl_seconds: int,
    ) -> dict[str, Any] | None:
        s = get_settings()
        if not s.OAG_ENABLED:
            return None

        cached = cache_manager.get_json(cache_key)
        if cached is not None:
            with self._lock:
                self.cache_hits += 1
            return cached

        primary, secondary = self._keys_for(service)
        candidates: list[tuple[str, str]] = []
        if _is_valid_key(primary):
            candidates.append(("primary", primary))
        if _is_valid_key(secondary):
            candidates.append(("secondary", secondary))
        if not candidates:
            return None

        self._acquire_quota()
        url = f"{s.OAG_BASE_URL.rstrip('/')}/{path.lstrip('/')}"

        for slot, key in candidates:
            try:
                with self._lock:
                    self.total_api_calls += 1
                headers = {"Subscription-Key": key, "Accept": "application/json"}
                if httpx.Client is _DEFAULT_HTTPX_CLIENT_CLS:
                    if self._pooled_client is None or self._pooled_client.is_closed:
                        self._pooled_client = httpx.Client(
                            timeout=s.OAG_TIMEOUT_SECONDS,
                            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
                        )
                    resp = self._pooled_client.get(url, params=params, headers=headers)
                else:
                    with httpx.Client(timeout=s.OAG_TIMEOUT_SECONDS) as client:
                        resp = client.get(url, params=params, headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    with self._lock:
                        self.active_key_slot[service] = slot
                        self.last_error = None
                    cache_manager.set_json(cache_key, data, ttl_seconds=ttl_seconds)
                    metrics_recorder.add_log(
                        "INFO",
                        "OAGClient",
                        f"OAG {service} GET /{path.lstrip('/')} succeeded ({slot} key)",
                        {"status": 200},
                    )
                    return data

                # Rotate to secondary key if primary fails auth or rate limit
                err_msg = f"OAG {service} returned HTTP {resp.status_code}"
                logger.warning("%s using %s key.", err_msg, slot)
                with self._lock:
                    self.errors += 1
                    self.last_error = err_msg
                if resp.status_code not in {401, 403, 429}:
                    break
            except Exception as exc:
                err_msg = f"OAG {service} request error: {type(exc).__name__}"
                logger.warning("%s (%s)", err_msg, exc)
                with self._lock:
                    self.errors += 1
                    self.last_error = err_msg
        return None

    # ------------------------------------------------------------------
    # 1. OAG Flight Info API (GET /flight-instances?version=v2&...)
    # ------------------------------------------------------------------
    def _parse_flight_instance(
        self,
        item: dict[str, Any],
        *,
        idx: int,
        date_str: str,
        default_orig: str = "",
        default_dest: str = "",
    ) -> dict[str, Any] | None:
        carrier_obj = item.get("carrier") or item.get("carrierCode") or {}
        if isinstance(carrier_obj, dict):
            carrier = str(carrier_obj.get("iata") or carrier_obj.get("icao") or "").upper()
        else:
            carrier = str(carrier_obj or "").upper()
        fnum_raw = str(item.get("flightNumber") or "").strip()
        flight_number = f"{carrier}{fnum_raw}" if carrier and fnum_raw else fnum_raw
        if not flight_number:
            return None

        op_flight = (item.get("codeshare") or {}).get("operatingFlight") or {}
        op_code = str(op_flight.get("code") or "").strip().upper()
        op_num = str(op_flight.get("serviceNumber") or "").strip()
        operating_designator = f"{op_code}{op_num}" if op_code and op_num else flight_number

        dep_obj = item.get("departure") or {}
        arr_obj = item.get("arrival") or {}
        orig = (
            str((dep_obj.get("airport") or {}).get("iata") or default_orig or "").strip().upper()
        )
        dest = (
            str((arr_obj.get("airport") or {}).get("iata") or default_dest or "").strip().upper()
        )
        if not orig or not dest or orig == dest:
            return None

        dep_dt = _combine_oag_datetime(
            (dep_obj.get("date") or {}).get("utc") or (dep_obj.get("date") or {}).get("local"),
            (dep_obj.get("time") or {}).get("utc") or (dep_obj.get("time") or {}).get("local"),
        )
        arr_dt = _combine_oag_datetime(
            (arr_obj.get("date") or {}).get("utc") or (arr_obj.get("date") or {}).get("local"),
            (arr_obj.get("time") or {}).get("utc") or (arr_obj.get("time") or {}).get("local"),
        )
        elapsed = int(item.get("elapsedTime") or 180)
        if dep_dt >= arr_dt:
            arr_dt = (
                datetime.fromisoformat(dep_dt) + timedelta(minutes=max(45, elapsed))
            ).isoformat()

        ac_obj = item.get("aircraftType") or {}
        if isinstance(ac_obj, dict):
            aircraft = (ac_obj.get("iata") or ac_obj.get("icao") or "").strip() or None
        else:
            aircraft = str(ac_obj).strip() or None
        raw_terminal = str(dep_obj.get("terminal") or "").strip() or None
        raw_gate = str(dep_obj.get("gate") or "").strip() or None
        stops = int(((item.get("segmentInfo") or {}).get("numberOfStops")) or 0)
        codeshare_note = (
            f" (operated as {operating_designator})"
            if operating_designator and operating_designator != flight_number
            else ""
        )

        rec = {
            "id": f"oag:fi:{flight_number}:{orig}:{dest}:{date_str}:{idx}",
            "flight_number": flight_number,
            "airline_code": carrier or "OAG",
            "airline_name": f"{carrier} (OAG Live)",
            "origin_code": orig,
            "origin_city": orig,
            "destination_code": dest,
            "destination_city": dest,
            "scheduled_departure": dep_dt,
            "scheduled_arrival": arr_dt,
            "estimated_departure": dep_dt,
            "estimated_arrival": arr_dt,
            "status": "ON_TIME",
            "delay_minutes": 0,
            "disruption_reason": None,
            "terminal": raw_terminal,
            "gate": raw_gate,
            "aircraft_type": aircraft,
            "stops": stops,
            "base_fare": 175.0,
            "total_seats": 16,
            "available_seats": 16,
            "duration_minutes": max(45, elapsed),
            "fare_difference": 0.0,
            "suitability_score": max(65, 95 - 12 * stops),
            "recommendation_reason": (
                f"OAG Flight Info live {'nonstop' if stops == 0 else f'{stops}-stop'} schedule"
                f"{codeshare_note}"
            ),
            "available_seat_numbers": [
                "10A", "10C", "11A", "11C", "12A", "12C",
                "14A", "14C", "15A", "15C", "16A", "16C",
            ],
            "data_source": "OAG_FLIGHT_INFO",
            "source_type": "OAG_LIVE",
            "source_label": "OAG Live Schedule",
            "fare_source": "SIMULATED_FARE",
            "fare_source_label": "Simulated Fare",
            "is_live_external": True,
            "is_codeshare": bool(op_code and op_code != carrier),
        }
        cache_manager.set_json(f"oag:offer:{rec['id']}", rec, ttl_seconds=1800)
        return rec

    def get_flight_instances(
        self,
        *,
        origin_code: str,
        destination_code: str,
        departure_date: str | None = None,
        carrier_code: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        orig = origin_code.strip().upper()
        dest = destination_code.strip().upper()
        carrier = carrier_code.strip().upper() if carrier_code else None
        date_str = (departure_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
        cache_key = f"oag:flight-instances:{orig}:{dest}:{date_str}:{carrier or 'ALL'}:{limit}"

        params: dict[str, Any] = {
            "version": "v2",
            "DepartureDateTime": date_str,
            "ArrivalDateTime": date_str,
            "DepartureAirport": orig,
            "ArrivalAirport": dest,
            "CodeType": "IATA,ICAO",
            "Limit": min(max(limit, 1), 10),
        }
        if carrier:
            params["CarrierCode"] = carrier

        raw = self._get_json(
            service="flight_info",
            path="/flight-instances",
            params=params,
            cache_key=cache_key,
            ttl_seconds=max(1800, get_settings().OAG_CACHE_TTL_SECONDS),
        )
        if not raw or not isinstance(raw.get("data"), list):
            return []

        results: list[dict[str, Any]] = []
        for idx, item in enumerate(raw["data"]):
            parsed = self._parse_flight_instance(
                item, idx=idx, date_str=date_str, default_orig=orig, default_dest=dest
            )
            if parsed:
                results.append(parsed)
        return results

    def get_flight_instances_with_status(
        self,
        *,
        origin_code: str,
        destination_code: str,
        departure_date: str | None = None,
        carrier_code: str | None = None,
        limit: int = 10,
    ) -> tuple[list[dict[str, Any]], str, str | None]:
        """Fetch OAG flight instances along with explicit availability status (never raises)."""
        if not self.is_service_ready("flight_info"):
            return [], "disabled", None
        before_errors = self.errors
        try:
            items = self.get_flight_instances(
                origin_code=origin_code,
                destination_code=destination_code,
                departure_date=departure_date,
                carrier_code=carrier_code,
                limit=limit,
            )
            if not items and self.errors > before_errors:
                return [], "unavailable", self.last_error or "OAG flight schedules temporarily unavailable."
            return items, "ok", None
        except Exception as exc:
            return [], "unavailable", f"OAG flight schedules temporarily unavailable ({type(exc).__name__})."

    def get_carrier_flights(
        self,
        carrier_code: str,
        *,
        departure_date: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        """Fetch and cache up to 10 real OAG flights for an airline carrier."""
        carrier = carrier_code.strip().upper()
        date_str = (departure_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
        parsed_cache_key = f"oag:carrier-parsed:{carrier}:{date_str}:{limit}"
        cached = cache_manager.get_json(parsed_cache_key)
        if isinstance(cached, list) and cached:
            for item in cached:
                cache_manager.set_json(f"oag:offer:{item['id']}", item, ttl_seconds=1800)
            return cached

        raw = self._get_json(
            service="flight_info",
            path="/flight-instances",
            params={
                "version": "v2",
                "DepartureDateTime": date_str,
                "CarrierCode": carrier,
                "CodeType": "IATA",
                "Limit": min(max(limit, 1), 10),
            },
            cache_key=f"oag:carrier-raw:{carrier}:{date_str}:{min(max(limit, 1), 10)}",
            ttl_seconds=max(1800, get_settings().OAG_CACHE_TTL_SECONDS),
        )
        results: list[dict[str, Any]] = []
        seen_fn: set[str] = set()
        if raw and isinstance(raw.get("data"), list):
            parsed_all: list[dict[str, Any]] = []
            for idx, item in enumerate(raw["data"]):
                p = self._parse_flight_instance(item, idx=idx, date_str=date_str)
                if p and p["flight_number"] not in seen_fn:
                    seen_fn.add(p["flight_number"])
                    parsed_all.append(p)
            # Prefer non-codeshare operating flights first
            parsed_all.sort(key=lambda r: (1 if r.get("is_codeshare") else 0, r["scheduled_departure"]))
            results = parsed_all[:limit]

        if results:
            cache_manager.set_json(
                parsed_cache_key, results, ttl_seconds=max(1800, get_settings().OAG_CACHE_TTL_SECONDS)
            )
        return results

    # ------------------------------------------------------------------
    # 2. OAG Connections API (GET /flight-connections?version=v1&...)
    # ------------------------------------------------------------------
    def get_connections(
        self,
        *,
        origin_code: str,
        destination_code: str,
        departure_date: str | None = None,
        limit: int = 6,
    ) -> list[dict[str, Any]]:
        orig = origin_code.strip().upper()
        dest = destination_code.strip().upper()
        date_str = (departure_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
        cache_key = f"oag:connections:{orig}:{dest}:{date_str}:{limit}"

        raw = self._get_json(
            service="connections",
            path="/flight-connections",
            params={
                "version": "v1",
                "DepartureAirport": orig,
                "ArrivalAirport": dest,
                "DepartureDate": date_str,
                "Limit": limit,
            },
            cache_key=cache_key,
            ttl_seconds=get_settings().OAG_CACHE_TTL_SECONDS,
        )
        if not raw or not isinstance(raw.get("data"), list):
            return []

        results: list[dict[str, Any]] = []
        for idx, conn in enumerate(raw["data"]):
            # Live OAG Connections v1 returns leg1, leg2, leg3... (or legs list in some schemas)
            legs = list(conn.get("legs") or [])
            if not legs:
                for leg_key in ("leg1", "leg2", "leg3", "leg4"):
                    if isinstance(conn.get(leg_key), dict):
                        legs.append(conn[leg_key])
            if not legs:
                continue

            first_leg = legs[0]
            last_leg = legs[-1]
            c_obj = first_leg.get("carrierCode") or {}
            carrier = str(
                (c_obj.get("iata") if isinstance(c_obj, dict) else c_obj) or "OAG"
            ).upper()
            fnum = str(first_leg.get("flightNumber") or "").strip()
            lead_flight = f"{carrier}{fnum}" if fnum else f"CONN-{idx+1}"

            via_points: list[str] = []
            for leg in legs[:-1]:
                arr_ap = (leg.get("arrival") or {}).get("airport") or leg.get("arrivalAirport") or {}
                via_code = str(arr_ap.get("iata") or arr_ap.get("iataCode") or "").upper()
                if via_code:
                    via_points.append(via_code)
            via_label = ", ".join(via_points)

            first_dep_time = ((first_leg.get("departure") or {}).get("localTime")) or "09:00:00"
            dep_dt_str = _combine_oag_datetime(date_str, first_dep_time.replace(":", "")[:4])
            dep_dt = datetime.fromisoformat(dep_dt_str)
            elapsed = int(
                conn.get("elapsedTime")
                or conn.get("totalElapsedTime")
                or (210 + 60 * max(0, len(legs) - 1))
            )
            arr_dt = dep_dt + timedelta(minutes=max(60, elapsed))

            last_c_obj = last_leg.get("carrierCode") or {}
            last_carrier = str(
                (last_c_obj.get("iata") if isinstance(last_c_obj, dict) else last_c_obj) or carrier
            ).upper()
            terminal = str(((first_leg.get("departure") or {}).get("terminalCode")) or "T1")
            eq_type = str(((first_leg.get("equipment") or {}).get("aircraftType")) or "Connecting Jet")

            results.append(
                {
                    "id": f"oag:conn:{lead_flight}:{orig}:{dest}:{date_str}:{idx}",
                    "flight_number": lead_flight,
                    "airline_code": carrier,
                    "airline_name": f"{carrier} Connecting Route (OAG)",
                    "origin_code": orig,
                    "origin_city": orig,
                    "destination_code": dest,
                    "destination_city": dest,
                    "scheduled_departure": dep_dt.isoformat(),
                    "scheduled_arrival": arr_dt.isoformat(),
                    "estimated_departure": dep_dt.isoformat(),
                    "estimated_arrival": arr_dt.isoformat(),
                    "status": "ON_TIME",
                    "delay_minutes": 0,
                    "disruption_reason": None,
                    "terminal": terminal,
                    "gate": "TBD",
                    "aircraft_type": eq_type,
                    "stops": max(0, len(legs) - 1),
                    "base_fare": 165.0,
                    "total_seats": 8,
                    "available_seats": 8,
                    "duration_minutes": max(60, elapsed),
                    "fare_difference": 0.0,
                    "suitability_score": max(55, 88 - 10 * max(0, len(legs) - 1)),
                    "recommendation_reason": (
                        f"OAG Connections live {len(legs)}-leg route via {via_label}"
                        if via_label
                        else "OAG Connections live route"
                    ),
                    "available_seat_numbers": ["16A", "16C", "17D"],
                    "data_source": "OAG_CONNECTIONS",
                    "is_live_external": True,
                    "connection_legs": legs,
                    "via_airports": via_points,
                    "last_leg_carrier": last_carrier,
                }
            )
        return results

    # ------------------------------------------------------------------
    # 3. OAG Master Data API (/locations, /carriers, /equipment)
    # ------------------------------------------------------------------
    def get_airport_master_data(self, airport_code: str) -> dict[str, Any] | None:
        code = airport_code.strip().upper()
        raw = self._get_json(
            service="master_data",
            path="/locations",
            params={"version": "v1", "AirportCode": code, "CodeType": "IATA", "Limit": 1},
            cache_key=f"oag:master:airport:{code}",
            ttl_seconds=3600,
        )
        if not raw:
            return None
        items = raw.get("data") if isinstance(raw, dict) else raw
        if not isinstance(items, list) or not items:
            return None
        return {"source": "OAG_MASTER_DATA", "airport_code": code, "record": items[0]}

    def get_carrier_master_data(self, carrier_code: str) -> dict[str, Any] | None:
        code = carrier_code.strip().upper()
        raw = self._get_json(
            service="master_data",
            path="/carriers",
            params={"version": "v1", "CarrierCode": code, "CodeType": "IATA", "Limit": 1},
            cache_key=f"oag:master:carrier:{code}",
            ttl_seconds=3600,
        )
        if not raw:
            return None
        items = raw.get("data") if isinstance(raw, dict) else raw
        if not isinstance(items, list) or not items:
            return None
        return {"source": "OAG_MASTER_DATA", "carrier_code": code, "record": items[0]}

    def search_near_flights(
        self,
        *,
        origin_code: str,
        destination_code: str,
        departure_date: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch nearest upcoming OAG Flight Info + Connections concurrently with TTL caching."""
        orig = origin_code.strip().upper()
        dest = destination_code.strip().upper()
        date_str = (departure_date or datetime.now(timezone.utc).strftime("%Y-%m-%d"))[:10]
        near_key = f"oag:near:{orig}:{dest}:{date_str}"
        cached = cache_manager.get_json(near_key)
        if cached is not None:
            return cached

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_direct = pool.submit(
                self.get_flight_instances,
                origin_code=orig,
                destination_code=dest,
                departure_date=date_str,
                limit=6,
            )
            f_conns = pool.submit(
                self.get_connections,
                origin_code=orig,
                destination_code=dest,
                departure_date=date_str,
                limit=4,
            )
            direct = f_direct.result()
            conns = f_conns.result()

        combined = [*direct, *conns]
        for item in combined:
            cache_manager.set_json(f"oag:offer:{item['id']}", item, ttl_seconds=900)
        combined.sort(key=lambda f: (f.get("stops", 0), f.get("estimated_departure", "")))
        cache_manager.set_json(near_key, combined, ttl_seconds=get_settings().OAG_CACHE_TTL_SECONDS)
        return combined

    def check_health(self) -> dict[str, Any]:
        s = get_settings()
        return {
            "enabled": bool(s.OAG_ENABLED),
            "base_url": s.OAG_BASE_URL,
            "subscriptions": {
                "flight_info_configured": self.is_service_ready("flight_info"),
                "connections_configured": self.is_service_ready("connections"),
                "master_data_configured": self.is_service_ready("master_data"),
            },
            "active_key_slots": dict(self.active_key_slot),
            "total_api_calls": self.total_api_calls,
            "cache_hits": self.cache_hits,
            "errors": self.errors,
            "last_error": self.last_error,
        }


oag_client = OAGClient()
