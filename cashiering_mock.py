"""Fictional OHIP-shaped responses used by the Cashiering demo and tests."""
from urllib.parse import urlsplit

from config import Config
from ohip_client import OHIPClient


class MockResponse:
    def __init__(self, status, data):
        self.status_code = status
        self.data = data
        self.headers = {}

    def json(self):
        return self.data


class CashieringMockSession:
    def request(self, method, url, params=None, **kwargs):
        path = urlsplit(url).path
        params = params or {}
        if method == "POST" and path == "/oauth/v1/tokens":
            return MockResponse(200, {"access_token": "fictional-token", "expires_in": 3600})
        if method != "GET":
            raise AssertionError("The simulator received an unexpected method.")
        reservations = fictional_reservations()
        if path.endswith("/reservationSummaries"):
            return MockResponse(200, {"reservationInfoList": reservations[:20], "hasMore": True})
        if path.endswith("/reservations"):
            room, name = params.get("roomId"), params.get("surname", "").casefold()
            rows = [row for row in reservations
                    if (not room or row["roomStay"]["roomId"] == room)
                    and row["reservationGuest"]["surname"].casefold().startswith(name)]
            offset, limit = params.get("offset", 0), params.get("limit", 20)
            return MockResponse(200, {"reservations": {"reservationInfo": rows[offset:offset + limit],
                                                        "hasMore": offset + limit < len(rows)}})
        if path.endswith("/transactionCodes"):
            return MockResponse(200, {"transactionCodes": [
                {"code": "9001", "description": {"defaultText": "Demo Restaurant"},
                 "classification": {"type": "Revenue", "transactionType": {"code": "FoodAndBeverage"},
                                    "group": {"code": "DINING"}, "subgroup": {"code": "MEALS"}},
                 "trxSetup": {"inactive": False, "revenue": True, "manualPosting": True,
                              "taxInclusive": True, "checkNoRequired": True}},
                {"code": "9002", "description": {"defaultText": "Demo Beverage"},
                 "classification": {"type": "Revenue", "transactionType": {"code": "FoodAndBeverage"},
                                    "group": {"code": "OUTLETS"}, "subgroup": {"code": "DRINKS"}},
                 "trxSetup": {"inactive": False, "revenue": True}},
                {"code": "9999", "description": {"defaultText": "Demo Inactive"},
                 "classification": {"type": "Revenue", "transactionType": {"code": "FoodAndBeverage"}},
                 "trxSetup": {"inactive": True, "revenue": True}},
                {"code": "9003", "description": {"defaultText": "Demo Lodging"},
                 "classification": {"type": "Revenue", "transactionType": {"code": "Lodging"}},
                 "trxSetup": {"inactive": False, "revenue": True}},
                {"code": "9100", "description": {"defaultText": "Demo Payment"},
                 "classification": {"type": "Payment"}, "trxSetup": {"inactive": False}}]})
        if path.endswith("/cashiers"):
            rows = [{"cashierId": 101, "name": "Demo Interface Cashier", "cashierType": "InterfaceCashier",
                     "currencyCode": "USD", "inactive": False, "open": False}] if params.get("appUser") == "demo-interface" else []
            return MockResponse(200, {"cashiers": rows, "hasMore": False})
        if path.endswith("/folios"):
            zero = {"amount": 0, "currencyCode": "USD"}
            return MockResponse(200, {"reservationFolioInformation": {"folioWindows": [
                {"folioWindowNo": 1, "revenue": zero, "payment": zero, "balance": zero,
                 "folios": [{"postings": []}]}]}})
        if path.endswith("/transactions"):
            return MockResponse(200, {"reservationFolioInformation": [{"folioWindows": [
                {"folioWindowNo": 1, "folios": [{"postings": [{"transactionNo": 123456,
                    "reference": "DEMO-POS-PRIVATE", "transactionCode": "9001"}]}]}]}]})
        if "/reservations/" in path:
            rows = [row for row in reservations if row["reservationIdList"][0]["id"] == path.split("/")[-1]]
            return MockResponse(200, {"reservations": {"reservation": rows}})
        return MockResponse(404, {})

    def close(self):
        pass


def fictional_reservations():
    examples = [("Aster", "Sample", "0012"), ("Rowan", "Sample", "0012"), ("June", "Example", "0013")]
    examples += [("Guest", f"Example{index}", f"{index:04d}") for index in range(20, 40)]
    return [{"reservationIdList": [{"type": "Reservation", "id": str(70001 + index)}],
             "roomStay": {"roomId": room, "arrivalDate": "2026-12-15", "departureDate": "2026-12-18"},
             "reservationGuest": {"givenName": first, "surname": last},
             "reservationStatus": "CheckedIn",
             "cashiering": {"billingPrivileges": {"postingRestriction": index == 2}},
             "sharedGuests": [{"reservationId": {"id": str(70002 - index), "type": "Reservation"}}] if index < 2 else []}
            for index, (first, last, room) in enumerate(examples)]


def mock_client():
    return OHIPClient(Config(gateway_url="https://demo.invalid", token_url="https://demo.invalid/oauth/v1/tokens",
                             hotel_id="DEMO", enterprise_id="DEMO", app_key="fictional-key",
                             client_id="fictional-client", client_secret="fictional-secret",
                             scope="urn:opc:hgbu:ws:__myscopes__"), session=CashieringMockSession())
