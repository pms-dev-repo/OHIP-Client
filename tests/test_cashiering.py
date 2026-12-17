"""Offline contract and Streamlit workflow tests using fictional property data."""
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

import pytest
import requests
from streamlit.testing.v1 import AppTest

from cashiering import (FOLIO_FETCH, Cashiering, cashier_rows, charge_payload, code_rows,
                       folio_rows, restriction, room_query, room_rows, safe_preview,
                       write_enable_requested)
from cashiering_mock import MockResponse, mock_client
from cashiering_ui import TABS


@pytest.fixture
def pos(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", Mock(side_effect=AssertionError("Live HTTP forbidden")))
    client = mock_client()
    client.session.request = Mock(wraps=client.session.request)
    return Cashiering(client, authorized_reads=True, environment="Mock")


def test_oauth_requests_and_read_contract(pos):
    pos.authenticate()
    rows, more = room_rows(pos.read("getHotelReservations", room_query("", "", 0)))
    assert len(rows) == 20 and more
    rows, more = room_rows(pos.read("getHotelReservations", room_query("0012", "sample", 0)))
    assert not more and [row["Room"] for row in rows] == ["0012", "0012"]
    assert len({row["Reservation ID"] for row in rows}) == 2
    assert all(row["Shares"] == 1 and row["No Post"] is False for row in rows)
    assert room_rows(pos.read("getHotelReservations", room_query("", "", 20)))[0]
    cashiers = cashier_rows(pos.read("getCashiers", {"appUser": "demo-interface", "limit": 20, "offset": 0}))
    assert cashiers[0]["Cashier ID"] == 101
    codes = code_rows(pos.read("getTransactionCodes", {"hotelIds": "DEMO", "includeInactive": "true"}))
    assert [row["Revenue candidate"] for row in codes] == [True, True, False]
    windows, postings = folio_rows(pos.read("getFolio", {"fetchInstructions": FOLIO_FETCH}, "70001"))
    assert windows[0]["Balance"] == "0 USD" and postings == []
    calls = pos.client.session.request.call_args_list
    auth, *gets = calls
    assert auth.args == ("POST", "https://demo.invalid/oauth/v1/tokens")
    assert auth.kwargs["headers"]["enterpriseId"] == "DEMO"
    assert auth.kwargs["data"]["grant_type"] == "client_credentials"
    assert auth.kwargs["data"]["scope"] == "urn:opc:hgbu:ws:__myscopes__"
    for call in gets:
        assert call.args[0] == "GET"
        assert call.kwargs["headers"]["x-hotelid"] == "DEMO"
        assert call.kwargs["headers"]["Authorization"] == "Bearer fictional-token"
        assert UUID(call.kwargs["headers"]["x-request-id"])
    assert gets[1].kwargs["params"]["roomId"] == "0012"
    assert gets[-1].args[1].endswith("/reservations/70001/folios")
    assert "fictional-token" not in str(pos.history)
    assert "Sample" not in str(pos.history)


def make_payload(pos):
    row = {"Room": "0012", "Status": "CheckedIn", "No Post": False}
    return charge_payload(pos.hotel, row, 101, [("9001", "13.70"), ("9002", "5.20")],
                          "USD", "DEMO-CHK", "DEMO-REF", "Demo Bistro", "Demo meal", 1)


def test_financial_simulation_reconciliation_duplicate_and_reversal(pos):
    payload = make_payload(pos)
    preview = safe_preview(payload)
    assert "Demo meal" not in str(preview)
    assert "DEMO-REF" not in str(preview)
    assert payload["criteria"]["charges"][1]["price"]["amount"] == 5.2
    rejected = pos.mock_post("70001", payload, "DEMO-REF", "Oracle rejection")
    assert rejected["HTTP status"] == 400 and not pos.posted
    assert rejected["Simulated response"]["o:errorCode"] == "DEMO-CASHIER-REJECTED"
    uncertain = pos.mock_post("70001", payload, "DEMO-REF", "Timeout after acceptance", folio_visible=True)
    assert uncertain["HTTP status"] is None
    assert pos.mock_post("70001", payload, "DEMO-REF")["Result"] == "Reconciliation required before retry"
    ref = next(iter(pos.posted))
    with pytest.raises(ValueError, match="Reconcile"):
        pos.preview_void(ref)
    assert pos.mock_check(ref)["HTTP status"] == 200
    assert pos.mock_post("different-reservation", payload, "demo-ref")["Result"] == "Duplicate reference blocked"
    windows, postings = pos.mock_folio("70001", [], [])
    assert Decimal(windows[0]["Balance"].split()[0]) == Decimal("18.90")
    assert len(postings) == 2
    preview, result = pos.preview_void(ref)
    assert preview["originalTransactionNumbers"] == [1, 2]
    assert [line["postingQuantity"] for line in preview["payload"]["criteria"]["charges"]] == [-1, -1]
    assert result["HTTP status"] is None
    assert not write_enable_requested(configured=True, authorized_uat=True, confirmed=True)
    pos.client.session.request.assert_not_called()


@pytest.mark.parametrize("value", ["NaN", "Infinity", "0", "-1", "1.2345", "x"])
def test_invalid_charge_values(pos, value):
    with pytest.raises(ValueError, match="Each amount"):
        charge_payload(pos.hotel, {"Room": "0012", "Status": "CheckedIn", "No Post": False},
                       101, [("9001", value)], "USD", "CK", "REF", "Outlet", "Dinner", 1)


@pytest.mark.parametrize("no_post", [True, None])
def test_no_post_blocks_preview(pos, no_post):
    with pytest.raises(ValueError, match="No Post"):
        charge_payload(pos.hotel, {"Room": "0012", "Status": "CheckedIn", "No Post": no_post},
                       101, [("9001", "17.50")], "USD", "CK", "REF", "Outlet", "Dinner", 1)


def test_restriction_unknown_and_indicator():
    assert restriction({}) is None
    assert restriction({"reservationIndicators": [{"indicatorName": "No Post"}]}) is True


def test_unauthorized_calls_and_http_error_sanitization(pos):
    pos.authorized_reads = False
    with pytest.raises(ValueError):
        pos.authenticate()
    with pytest.raises(ValueError):
        pos.read("getFolio", reservation="70001")
    pos.authorized_reads = True
    with pytest.raises(ValueError):
        pos.read("postBillingCharges", reservation="70001")
    pos.client.session.request.assert_not_called()
    pos.authenticate()
    response = MockResponse(403, {"o:errorCode": "OPERA-901", "detail": "SAMPLE_GUEST_NAME"})
    response.headers["opc-request-id"] = "101a2182-e250-45e1-b079-39ba67f2f028"
    pos.client.session.request.return_value = response
    with pytest.raises(ValueError, match="HTTP 403.*OPERA-901") as error:
        pos.read("getFolio", reservation="70001")
    assert "SAMPLE_GUEST_NAME" not in str(error.value) + str(pos.history)
    assert pos.history[-1]["Correlation ID"] == response.headers["opc-request-id"]
    pos.client.session.request.return_value = MockResponse(204, None)
    assert pos.read("getFolio", reservation="70001") == {}


def test_folio_fixture_with_payment_and_reference():
    amount = {"amount": 17.50, "currencyCode": "USD"}
    windows, postings = folio_rows({"reservationFolioInformation": {"folioWindows": [{
        "folioWindowNo": 1, "payment": amount, "folios": [{"postings": [
            {"transactionNo": 2, "transactionDate": "2026-12-15", "transactionCode": "9100",
             "transactionType": "Payment", "reference": "DEMO-RECEIPT", "postedAmount": amount,
             "creditCardId": "PRIVATE-DATA"}]}]}]}})
    assert windows[0]["Payments"] == "17.5 USD"
    assert postings[0]["Reference"] == "DEMO-RECEIPT"
    assert "PRIVATE-DATA" not in str(postings)


def test_demo_workflow_in_streamlit(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", Mock(side_effect=AssertionError("Live HTTP forbidden")))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    app.sidebar.radio[0].set_value("Cashiering / POS").run()
    assert not app.exception and tuple(tab.label for tab in app.tabs) == TABS

    def click(label):
        next(button for button in app.button if button.label == label).click().run()
        assert not app.exception and not app.error

    next(box for box in app.text_input if box.label == "Room number").set_value("0012")
    click("Find in-house reservations")
    app.selectbox(key="pos_demo_reservation_choice").set_value("70001").run()
    click("Use this reservation")
    click("Refresh posting restrictions")
    click("Read folio")
    click("Load transaction codes")
    click("Find assigned cashiers")
    for label, value in {"Amount · line 1": "17.50", "Check number": "DEMO-CHK",
                         "External transaction reference": "DEMO-REF", "Outlet name": "Demo",
                         "Posting description": "Fictional dinner"}.items():
        next(box for box in app.text_input if box.label == label).set_value(value)
    click("Run mock posting")
    click("Read folio")
    assert any("17.5" in str(table.value) for table in app.table)
    click("Preview full-check void")
    assert any('"postingQuantity": -1' in item.value for item in app.json)
