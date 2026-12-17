"""Cashiering contract and session workflow. Financial operations use a simulator."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import re
from time import monotonic
from urllib.parse import quote
from uuid import uuid4

from ohip_client import MESSAGES, OHIPError


SPEC = "https://github.com/oracle/hospitality-api-docs/tree/5ecefbfd1bb4765fc8248b1626b626492607a0a8/rest-api-specs/property/v1"
POS_GUIDE = "https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/"
ENDPOINTS = (
    ("GET", "getHotelReservations", "/rsv/v1/hotels/{hotel}/reservations", "Room inquiry"),
    ("GET", "getReservations", "/rsv/v1/reservations", "Enterprise alternative with hotelIds"),
    ("GET", "getReservationSummaries", "/fof/v1/hotels/{hotel}/reservationSummaries", "Front Office alternative"),
    ("GET", "getReservation", "/rsv/v1/hotels/{hotel}/reservations/{reservation}", "Refresh No Post and stay status"),
    ("GET", "getTransactionCodes", "/fof/config/v1/transactionCodes", "Property code configuration"),
    ("GET", "getCashiers", "/fof/config/v1/cashierDetails/cashiers", "Cashiers assigned to the integration user"),
    ("GET", "getFolio", "/csh/v1/hotels/{hotel}/reservations/{reservation}/folios", "Window totals and postings"),
    ("GET", "getGuestsTransactions", "/csh/v1/hotels/{hotel}/transactions", "Reservation transaction inquiry"),
    ("POST", "postBillingCharges", "/csh/v1/hotels/{hotel}/reservations/{reservation}/charges", "Mock post and void preview"),
    ("DELETE", "voidBillingCheckCharges", "/csh/v1/hotels/{hotel}/check/{checkNumber}/charges", "Confirm applicability with Oracle"),
)
PATHS = {operation: path for _, operation, path, _ in ENDPOINTS}
READS = {operation for method, operation, _, _ in ENDPOINTS if method == "GET"}
PAGE_SIZE = 20
FOLIO_FETCH = ["Windowbalances", "Postings", "Totalbalance"]
AUTHORIZED_WRITES = False
FOOD_AND_BEVERAGE_TYPE = "FoodAndBeverage"
REVENUE_TYPES = {FOOD_AND_BEVERAGE_TYPE, "Lodging", "Telephone", "Minibar", "Others"}


def path_for(operation, hotel, reservation=""):
    return PATHS[operation].format(hotel=quote(hotel, safe=""),
                                   reservation=quote(reservation, safe=""))


def room_query(room, surname, offset):
    return {"searchType": "InHouse", "limit": PAGE_SIZE, "offset": offset,
            "fetchInstructions": "Indicators",
            **{k: v.strip() for k, v in {"roomId": room, "surname": surname}.items() if v.strip()}}


def restriction(row):
    value = row.get("cashiering", {}).get("billingPrivileges", {}).get("postingRestriction")
    if value is True or any(re.sub(r"[^a-z]", "", item.get("indicatorName", "").lower()) == "nopost"
           for item in row.get("reservationIndicators", [])):
        return True
    return False if value is False else None


def room_rows(data):
    result = data.get("reservations", {})
    rows = []
    for row in result.get("reservationInfo", []):
        stay = row.get("roomStay", {})
        guest = row.get("reservationGuest", {})
        reservation = next((item["id"] for item in row.get("reservationIdList", [])
                            if item.get("type") == "Reservation" and item.get("id")), "")
        rows.append({"Reservation ID": str(reservation),
                     "Guest": guest.get("fullName") or " ".join(filter(None, (
                         guest.get("givenName"), guest.get("surname")))),
                     "Room": str(stay.get("roomId", "")), "Status": row.get("reservationStatus"),
                     "Arrival": stay.get("arrivalDate"), "Departure": stay.get("departureDate"),
                     "No Post": restriction(row), "Shares": len(row.get("sharedGuests", []))})
    return rows, result.get("hasMore") is True


def code_rows(data):
    rows = []
    for row in data.get("transactionCodes", []):
        setup = row.get("trxSetup") or {}
        classification = row.get("classification") or {}
        kind = classification.get("type")
        transaction_type = classification.get("transactionType") or {}
        subtype = transaction_type.get("code")
        inactive = setup.get("inactive")
        active = not inactive if isinstance(inactive, bool) else None
        revenue = kind == "Revenue" and setup.get("revenue") is not False and subtype not in ("Tax", "NonRevenue")
        food_and_beverage = revenue and subtype == FOOD_AND_BEVERAGE_TYPE
        classified_revenue = revenue and isinstance(subtype, str) and subtype in REVENUE_TYPES
        eligible = classified_revenue and active is True and setup.get("depositPostingOnly") is not True
        tax_fields = (
            ("Tax type", row.get("otaTaxType")),
            ("Tax code", transaction_type.get("taxCode")),
            ("Tax inclusive", setup.get("taxInclusive")),
            ("Non-taxable", setup.get("nonTaxable")),
            ("Generates type", setup.get("generatesType")),
            ("Generates configured", bool(row["generatesSetup"].get("generates"))
             if isinstance(row.get("generatesSetup"), dict) else None),
        )
        description = row.get("description", {})
        rows.append({"Transaction Code": row.get("code"),
                     "Description": description.get("defaultText") if isinstance(description, dict) else description,
                     "Transaction Type": subtype or kind,
                     "Revenue Group": (classification.get("group") or {}).get("code"),
                     "Revenue Subgroup": (classification.get("subgroup") or {}).get("code"),
                     "Active": active, "Posting Eligibility": eligible,
                     "Tax Configuration": " · ".join(f"{label}: {value}" for label, value in tax_fields
                                                     if value is not None),
                     "Food and Beverage": food_and_beverage, "Classified Revenue": classified_revenue,
                     "Unclassified Revenue": (revenue and not classified_revenue)
                     or (not kind and setup.get("revenue") is True)})
    return rows


def filter_codes(rows, *, food_and_beverage=True, active_only=True, term="", group=None, subgroup=None):
    term = term.strip().casefold()
    return [row for row in rows if row["Classified Revenue"]
            and (not food_and_beverage or row["Food and Beverage"])
            and (not active_only or row["Active"] is True)
            and (group is None or row["Revenue Group"] == group)
            and (subgroup is None or row["Revenue Subgroup"] == subgroup)
            and term in f"{row['Transaction Code'] or ''} {row['Description'] or ''}".casefold()]


def code_statistics(rows, visible):
    return {"Total codes retrieved": len(rows),
            "Food and Beverage": sum(row["Food and Beverage"] for row in rows),
            "Active Food and Beverage": sum(row["Food and Beverage"] and row["Active"] is True for row in rows),
            "Excluded codes": len(rows) - len(visible)}


def cashier_rows(data):
    return [{"Cashier ID": row.get("cashierId"), "Name": row.get("name"),
             "Active": None if "inactive" not in row else not row["inactive"],
             "Type": row.get("cashierType"), "Currency": row.get("currencyCode"),
             "Open": row.get("open"), "Reserved property": row.get("reservedResort")}
            for row in data.get("cashiers", [])]


def amount_display(value):
    return (f"{value['amount']} {value.get('currencyCode', '')}".strip()
            if isinstance(value, dict) and "amount" in value else None)


def folio_rows(data):
    windows, postings = [], []
    for window in data.get("reservationFolioInformation", {}).get("folioWindows", []):
        number = window.get("folioWindowNo")
        windows.append({"Window": number, "Charges": amount_display(window.get("revenue")),
                        "Payments": amount_display(window.get("payment")),
                        "Balance": amount_display(window.get("balance")), "More": window.get("hasMore")})
        for folio in window.get("folios", []):
            for row in folio.get("postings", []):
                postings.append({"Window": number, "Transaction": row.get("transactionNo"),
                                 "Date": row.get("transactionDate") or row.get("postingDate"),
                                 "Code": row.get("transactionCode"), "Type": row.get("transactionType"),
                                 "Check": row.get("checkNo"), "Reference": row.get("reference"),
                                 "Amount": amount_display(row.get("postedAmount")) or row.get("transactionAmount")})
    return windows, postings


def charge_payload(hotel, reservation, cashier, lines, currency, check, reference, outlet, description, window):
    if reservation["Status"] not in ("CheckedIn", "InHouse", "DueOut") or not reservation["Room"]:
        raise ValueError("Select an occupied, checked-in reservation.")
    if reservation["No Post"] is not False:
        raise ValueError("Refresh posting restrictions and confirm a clear No Post status.")
    if type(cashier) is not int or cashier < 1 or type(window) is not int or not 1 <= window <= 8:
        raise ValueError("Choose a positive cashier ID and a folio window between 1 and 8.")
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise ValueError("Enter a three-letter uppercase currency code.")
    if not check or len(check) > 200 or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", reference):
        raise ValueError("Enter a check number and an opaque POS reference of 1 to 80 characters.")
    if not outlet or not description or len(outlet) + len(reference) + 3 > 2000 or len(description) > 2000:
        raise ValueError("Enter an outlet and posting description within Oracle field limits.")
    if not 1 <= len(lines) <= 4000:
        raise ValueError("Enter at least one charge line.")
    charges = []
    for code, amount in lines:
        if not code or len(code) > 80:
            raise ValueError("Select a transaction code for every line.")
        try:
            price = Decimal(str(amount))
            if not price.is_finite() or not 0 < price <= Decimal("999999999999.999"):
                raise InvalidOperation
            if price != price.quantize(Decimal("0.001")):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            raise ValueError("Each amount must be positive with at most three decimal places.") from None
        charges.append({"transactionCode": code, "price": {"amount": float(price), "currencyCode": currency},
                        "postingQuantity": 1, "postingReference": f"{reference} | {outlet}",
                        "postingRemark": description, "checkNumber": check,
                        "financialTransactionIdList": [{"id": reference, "type": "string"}],
                        "folioWindowNo": window, "cashierId": cashier,
                        "applyRoutingInstructions": False, "usePackageAllowance": False, "autoPosting": True})
    return {"criteria": {"hotelId": hotel, "charges": charges}}


def safe_preview(payload):
    return {"criteria": {"hotelId": payload["criteria"]["hotelId"], "charges": [
        {**line, "postingReference": "[POS reference] | [outlet]", "postingRemark": "[description]",
         "checkNumber": "[check number]", "financialTransactionIdList": [{"id": "[POS reference]", "type": "string"}]}
        for line in payload["criteria"]["charges"]]}}


def reversal_preview(posting, original_transactions):
    return {"originalTransactionNumbers": list(original_transactions),
            "payload": {"criteria": {"hotelId": posting["criteria"]["hotelId"], "charges": [
                {**line, "postingQuantity": -line["postingQuantity"]}
                for line in posting["criteria"]["charges"]]}}}


def write_enable_requested(configured=False, authorized_uat=False, confirmed=False):
    """Future gate. Deployment configuration and property approval remain disabled in Phase 1."""
    return all((AUTHORIZED_WRITES, configured, authorized_uat, confirmed))


class Cashiering:
    def __init__(self, client, *, authorized_reads=False, environment="", hotel=""):
        self.client = client
        self.authorized_reads = authorized_reads
        self.environment = environment or "Configured property"
        self.hotel = hotel or client.config.hotel_id
        self.history = []
        self.posted = {}
        self.counter = 0

    def _record(self, operation, method, started, status, result, correlation=None, reference=None, error=None):
        record = {"Timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  "Environment": self.environment, "Hotel ID": self.hotel, "Operation": operation,
                  "Method": method, "HTTP status": status, "Response ms": round((monotonic() - started) * 1000),
                  "External reference": reference, "Result": result, "Correlation ID": correlation,
                  "Error details": error}
        self.history.append(record)
        del self.history[:-500]
        return record

    def read(self, operation, params=None, reservation=""):
        if not self.authorized_reads or operation not in READS:
            raise ValueError("Read access for this property and operation is required.")
        started = monotonic()
        self.client.last_method = self.client.last_status = None
        self.client.last_correlation_id = self.client.last_oracle_code = None
        correlation = str(uuid4())
        try:
            data = self.client.get(path_for(operation, self.hotel, reservation), params,
                                   headers={"x-request-id": correlation})
        except OHIPError as exc:
            status = exc.status_code or self.client.last_status
            if self.client.last_method == "POST":
                self._record("OAuth token", "POST", started, status, "Failed",
                             self.client.last_correlation_id or self.client.last_auth_request_id,
                             error=MESSAGES.get(status, "OAuth request failed or returned an unusable token."))
                raise ValueError(f"{operation} • OAuth failed before the read request • HTTP {status or 'unavailable'}") from None
            message = MESSAGES.get(status, "Check network, API access and response format.")
            if self.client.last_oracle_code:
                message += " Oracle code " + self.client.last_oracle_code
            self._record(operation, "GET", started, status, "Failed",
                         self.client.last_correlation_id or correlation, error=message)
            raise ValueError(f"{operation} • HTTP {status or 'unavailable'} • {message}") from None
        self._record(operation, "GET", started, self.client.last_status, "Success",
                     self.client.last_correlation_id or correlation)
        return data

    def authenticate(self):
        if not self.authorized_reads:
            raise ValueError("Property authorization is required before requesting a token.")
        started = monotonic()
        self.client.last_status = self.client.last_correlation_id = self.client.last_auth_request_id = None
        try:
            self.client.authenticate()
        except OHIPError as exc:
            status = exc.status_code or self.client.last_status
            self._record("OAuth token", "POST", started, status, "Failed",
                         self.client.last_correlation_id or self.client.last_auth_request_id,
                         error=MESSAGES.get(status, "OAuth request failed or returned an unusable token."))
            raise ValueError("Authentication failed. Check the configured OAuth credentials and gateway.") from None
        return self._record("OAuth token", "POST", started, self.client.last_status, "Success",
                            self.client.last_correlation_id or self.client.last_auth_request_id)

    def mock_post(self, reservation, payload, reference, outcome="Accepted", *, folio_visible=False):
        started = monotonic()
        key = sha256(reference.casefold().encode()).hexdigest()
        if key in self.posted:
            result = ("Reconciliation required before retry" if self.posted[key]["uncertain"]
                      else "Duplicate reference blocked")
            return self._record("postBillingCharges (mock)", "POST", started, None, result, reference=key[:12])
        if outcome == "Oracle rejection":
            result = self._record("postBillingCharges (mock)", "POST", started, 400,
                                  "Simulated cashier rejection", str(uuid4()), key[:12])
            return {**result, "Simulated response": {"o:errorCode": "DEMO-CASHIER-REJECTED",
                                                     "title": "Cashier cannot post this charge."}}
        simulate_timeout = outcome == "Timeout after acceptance"
        lines = payload["criteria"]["charges"]
        numbers = list(range(self.counter + 1, self.counter + len(lines) + 1))
        self.counter += len(lines)
        self.posted[key] = {"reservation": reservation, "payload": safe_preview(payload),
                            "transactions": numbers, "uncertain": simulate_timeout,
                            "folio_visible": folio_visible}
        result = self._record("postBillingCharges (mock)", "POST", started, None if simulate_timeout else 201,
                              "Outcome uncertain" if simulate_timeout else "Simulated charge accepted",
                              str(uuid4()), key[:12])
        if simulate_timeout:
            return result
        postings = [{"transactionNo": number, "folioWindowNo": line["folioWindowNo"],
                     "transactionCode": line["transactionCode"], "postedAmount": line["price"]}
                    for number, line in zip(numbers, lines)]
        return {**result, "Simulated response": {"postings": postings}}

    def mock_check(self, key):
        posting = self.posted[key]
        posting["uncertain"] = False
        return self._record("Reconcile charge (mock)", "GET", monotonic(), 200,
                            "Simulated postings found; duplicate blocked", reference=key[:12])

    def mock_folio(self, reservation, windows, postings):
        balances = {}
        for reference, posting in self.posted.items():
            if posting["reservation"] != reservation or not posting["folio_visible"]:
                continue
            for number, line in zip(posting["transactions"], posting["payload"]["criteria"]["charges"]):
                price = line["price"]
                window = line["folioWindowNo"]
                currency = price["currencyCode"]
                key = (window, currency)
                balances[key] = balances.get(key, Decimal(0)) + Decimal(str(price["amount"]))
                postings.append({"Window": window, "Transaction": number, "Date": datetime.now(timezone.utc).date().isoformat(),
                                 "Code": line["transactionCode"], "Type": "Revenue", "Check": "[check number]",
                                 "Reference": reference[:12], "Amount": amount_display(price)})
        for (window, currency), amount in balances.items():
            windows[:] = [row for row in windows if row["Window"] != window or row["Balance"] != f"0 {currency}"]
            total = f"{amount} {currency}"
            windows.append({"Window": window, "Charges": total, "Payments": f"0 {currency}", "Balance": total})
        return windows, postings

    def preview_void(self, key):
        posting = self.posted[key]
        if posting["uncertain"]:
            raise ValueError("Reconcile the original charge before previewing the void.")
        preview = reversal_preview(posting["payload"], posting["transactions"])
        result = self._record("Void full check (preview)", "POST", monotonic(), None,
                              "Preview generated", reference=key[:12])
        return preview, result
