"""Run authorized Eagle Aruba UAT reads locally and print aggregate diagnostics only."""
import argparse
from collections import Counter
import json
import os
from urllib.parse import urlsplit

import requests

from cashiering import (
    FOLIO_FETCH, PAGE_SIZE, REVENUE_TYPES, Cashiering, code_rows, code_statistics,
    filter_codes, folio_rows, restriction, room_query, room_rows,
)
from config import Config, ConfigurationError
from ohip_client import OHIPClient


OPERATIONS = ("OAuth token", "getHotelReservations", "getReservation", "getReservationSummaries",
              "getTransactionCodes", "getCashiers", "getFolio", "getGuestsTransactions")


class ReadOnlyUATSession(requests.Session):
    """Restrict this runner to the configured gateway and the exact OAuth endpoint."""

    def __init__(self, config):
        super().__init__()
        self.gateway = config.gateway_url.rstrip("/") + "/"
        self.token_url = config.token_url
        if urlsplit(self.token_url).path != "/oauth/v1/tokens":
            raise ConfigurationError("The UAT token URL must target /oauth/v1/tokens.")
        self.sent = {"OAuth token POST": 0, "Business GET": 0}

    def request(self, method, url, **kwargs):
        if method == "POST" and url == self.token_url:
            counter = "OAuth token POST"
        elif method == "GET" and url.startswith(self.gateway):
            counter = "Business GET"
        else:
            raise requests.RequestException("Request blocked by UAT read-only transport.")
        self.sent[counter] += 1
        return super().request(method, url, **{**kwargs, "allow_redirects": False})


def catalog_summary(data):
    rows = code_rows(data)
    result = code_statistics(rows, filter_codes(rows))
    fb = [row for row in rows if row["Food and Beverage"]]
    result.update({
        "Record count": len(rows),
        "Inactive Food and Beverage": sum(row["Active"] is False for row in fb),
        "Unknown active status for Food and Beverage": sum(row["Active"] is None for row in fb),
        "Unclassified revenue codes": sum(row["Unclassified Revenue"] for row in rows),
        "Food and Beverage with revenue group": sum(bool(row["Revenue Group"]) for row in fb),
        "Food and Beverage with revenue subgroup": sum(bool(row["Revenue Subgroup"]) for row in fb),
        "Food and Beverage with tax configuration": sum(bool(row["Tax Configuration"]) for row in fb),
        "Active Food and Beverage posting candidates": sum(row["Posting Eligibility"] for row in fb),
    })
    raw_codes = data.get("transactionCodes", [])
    type_codes = [(row.get("classification") or {}).get("transactionType") or {} for row in raw_codes]
    result["Documented transaction type values observed"] = {
        code: sum(metadata.get("code") == code for metadata in type_codes)
        for code in sorted(REVENUE_TYPES | {"Tax", "NonRevenue"})
        if any(metadata.get("code") == code for metadata in type_codes)
    }
    result["Missing or unrecognized transaction type"] = len(raw_codes) - sum(
        result["Documented transaction type values observed"].values())
    return result


def blocked_check(operation, inquiry, reason):
    return {"Check": inquiry, "Operation ID": operation, "Method": "POST" if operation == "OAuth token" else "GET",
            "Verdict": "BLOCKED", "HTTP status": None, "Response ms": None, "Record count": None,
            "Correlation ID": None, "Error details": reason, "Requests": []}


def validate_reads(service, app_user=""):
    """Process private response fields in memory. Return only counts and check results."""
    report = []

    def call(operation, inquiry, summarize, params=None, reservation=""):
        start = len(service.history)
        failure = None
        try:
            if operation == "OAuth token":
                service.authenticate()
                result = {}
            else:
                result = service.read(operation, params, reservation)
            details = summarize(result)
        except (ValueError, TypeError, KeyError, AttributeError):
            failure = "Request failed or response did not match the expected shape."
            details = {}
            result = {}
        request_fields = ("Operation", "Method", "HTTP status", "Response ms", "Result", "Correlation ID", "Error details")
        requests_log = [{key: row[key] for key in request_fields} for row in service.history[start:]]
        sent = next((row for row in reversed(requests_log) if row["Operation"] == operation), None)
        if not sent:
            check = blocked_check(operation, inquiry, requests_log[-1]["Error details"] if requests_log else failure)
        else:
            status = sent["HTTP status"]
            verdict = "BLOCKED" if status in (401, 403) else "FAIL" if failure else "PASS"
            check = {"Check": inquiry, "Operation ID": operation, "Verdict": verdict,
                     **{key: sent[key] for key in ("Method", "HTTP status", "Response ms", "Correlation ID")},
                     "Record count": details.pop("Record count", None),
                     "Error details": sent["Error details"] or failure, "Sanitized result": details}
        report.append({**check, "Requests": requests_log})
        return result

    def skip(operation, inquiry, reason):
        report.append(blocked_check(operation, inquiry, reason))

    def room_summary(data):
        rooms, more = room_rows(data)
        return {"Record count": len(rooms), "Has more": more,
                "Internal reservation identifiers present": any(row["Reservation ID"] for row in rooms),
                "In-house statuses only": all(
                    row["Status"] in ("InHouse", "CheckedIn", "DueOut") for row in rooms) if rooms else None,
                "No Post field present": any(row["No Post"] is not None for row in rooms)}

    call("OAuth token", "OCIM authentication", lambda data: {})
    if not service.history or service.history[-1]["Result"] != "Success":
        for operation in OPERATIONS[1:]:
            skip(operation, "Live validation", "Skipped after OAuth failure.")
        return report

    first = call("getHotelReservations", "In-house reservations, first page", room_summary, room_query("", "", 0))
    all_rooms, more = room_rows(first)
    for offset in range(PAGE_SIZE, PAGE_SIZE * 4, PAGE_SIZE):
        if not more:
            break
        seen = {row["Reservation ID"] for row in all_rooms if row["Reservation ID"]}

        def page_summary(data):
            rows, _ = room_rows(data)
            return {**room_summary(data), "New reservation IDs present": any(
                row["Reservation ID"] and row["Reservation ID"] not in seen for row in rows)}

        page = call("getHotelReservations", f"In-house pagination at offset {offset}", page_summary,
                    room_query("", "", offset))
        rows, more = room_rows(page)
        all_rooms += rows

    usable = [row for row in all_rooms if row["Room"] and row["Reservation ID"]]
    room_counts = Counter(row["Room"] for row in {row["Reservation ID"]: row for row in usable}.values())
    leading = next((row for row in usable if len(row["Room"]) > 1 and row["Room"].startswith("0")), None)
    shared = next((row for row in usable if row["Shares"] or room_counts[row["Room"]] > 1), None)
    selection = leading or shared or (usable[0] if usable else None)

    if selection:
        room_tests = [(selection, "Exact room search" if not leading else "Exact room search with leading zeros")]
        if shared and shared["Room"] != selection["Room"]:
            room_tests.append((shared, "Shared room search"))
        for row, check in room_tests:
            room = row["Room"]

            def match_room(data):
                matches, _ = room_rows(data)
                same = [match for match in matches if match["Room"] == room and match["Reservation ID"]]
                return {**room_summary(data), "Leading zeros tested": room.startswith("0") and len(room) > 1,
                        "Exact room and reservation match": any(
                            match["Reservation ID"] == row["Reservation ID"] for match in same),
                        "Multiple reservation IDs for exact room": len({r["Reservation ID"] for r in same}) > 1,
                        "Share indicator present": any(match["Shares"] for match in same)}

            call("getHotelReservations", check, match_room, room_query(room, "", 0))
    else:
        skip("getHotelReservations", "Room search", "No occupied room with an internal reservation ID was available.")

    call("getReservationSummaries", "Front Office in-house summaries",
         lambda data: {"Record count": len(data.get("reservationInfoList", [])),
                       "Summary totals present": bool(data.get("reservationsSummary")),
                       "Has more": data.get("hasMore") is True},
         {"searchType": "InHouse", "limit": PAGE_SIZE, "offset": 0})
    call("getTransactionCodes", "Transaction code classification", catalog_summary,
         {"hotelIds": service.hotel, "includeInactive": "true"})
    cashier_params = {"limit": PAGE_SIZE, "offset": 0, "includeInactive": "true"}
    if app_user:
        cashier_params["appUser"] = app_user
    call("getCashiers", "Cashier discovery", lambda data: {
        "Record count": len(data.get("cashiers", [])), "Assigned-user filter applied": bool(app_user),
        "Has more": data.get("hasMore") is True}, cashier_params)

    if not selection:
        for operation in ("getReservation", "getFolio", "getGuestsTransactions"):
            skip(operation, "Selected reservation", "No selected in-house reservation was available.")
        return report

    rid = selection["Reservation ID"]

    def reservation_summary(data):
        rows = data.get("reservations", {}).get("reservation", [])
        return {"Record count": len(rows), "Selected internal reservation ID verified": any(
                    item.get("type") == "Reservation" and item.get("id") == rid
                    for row in rows for item in row.get("reservationIdList", [])),
                "No Post status supplied": any(restriction(row) is not None for row in rows),
                "No Post restriction observed": any(restriction(row) is True for row in rows),
                "Shares present": any(bool(row.get("sharedGuests")) for row in rows)}

    def folio_summary(data):
        windows, postings = folio_rows(data)
        return {"Record count": len(postings), "Folio windows": len(windows), "Posted transactions present": bool(postings),
                "Window pagination indicated": any(row["More"] is True for row in windows)}

    call("getReservation", "Selected reservation and No Post", reservation_summary,
         {"fetchInstructions": ["Reservation", "Indicators"]}, rid)
    call("getFolio", "Selected reservation folio", folio_summary, {"fetchInstructions": FOLIO_FETCH}, rid)
    def transactions_summary(data):
        folios = data.get("reservationFolioInformation", [])
        count = sum(len(folio_rows({"reservationFolioInformation": folio})[1]) for folio in folios)
        return {"Reservation transaction structure present": bool(folios),
                "Record count": count, "Posted transactions present": count > 0}

    call("getGuestsTransactions", "Selected reservation transactions", transactions_summary, {"reservationList": rid})
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorized", action="store_true", help="Confirm Eagle Aruba approved this read-only test.")
    args = parser.parse_args()
    if not args.authorized:
        parser.error("Eagle Aruba UAT read authorization must be confirmed with --authorized.")
    try:
        config = Config.from_env("eagle-aruba-uat")
        config.validate(api=True)
        if config.chain_code != "EARC":
            raise ConfigurationError("The Eagle Aruba UAT profile must identify chain EARC.")
        with ReadOnlyUATSession(config) as session:
            service = Cashiering(OHIPClient(config, session=session), authorized_reads=True,
                                 environment=config.environment)
            operations = validate_reads(service, os.getenv("OHIP_POS_CASHIER_APP_USER", "").strip())
            print(json.dumps({"Environment": config.environment, "Hotel": config.hotel_id,
                              "Operations": operations, "Requests sent": session.sent,
                              "Financial writes": 0}, indent=2))
    except ValueError as exc:
        reason = str(exc) if isinstance(exc, ConfigurationError) else "The profile contains an invalid URL."
        print(json.dumps({"Outcome": reason, "Operations": [
            blocked_check(operation, "Local profile preflight", reason) for operation in OPERATIONS],
            "Requests sent": {"OAuth token POST": 0, "Business GET": 0}, "Financial writes": 0}, indent=2))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
