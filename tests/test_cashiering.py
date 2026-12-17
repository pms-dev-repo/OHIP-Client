"""Offline contract and Streamlit workflow tests using fictional property data."""
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock
from uuid import UUID

import pytest
import requests
from streamlit.testing.v1 import AppTest

from cashiering import (FOLIO_FETCH, Cashiering, cashier_rows, charge_payload, code_rows, code_statistics,
                       filter_codes, folio_rows, restriction, room_query, room_rows, safe_preview,
                       write_enable_requested)
from cashiering_mock import CashieringMockSession, MockResponse, mock_client
from cashiering_ui import TABS
from config import Config, ConfigurationError
from validate_cashiering_uat import ReadOnlyUATSession, validate_reads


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
    assert [row["Posting Eligibility"] for row in codes] == [True, True, False, True, False]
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
    assert app.radio(key="pos_source").options == ["Fictional demo"]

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
    assert app.checkbox(key="pos_demo_fb_only").value is True
    assert app.checkbox(key="pos_demo_active_only").value is True
    transaction_picker = lambda: next(box for box in app.selectbox if box.label == "Transaction code · line 1")
    assert transaction_picker().options == ["9001", "9002"]
    app.selectbox(key="pos_demo_code_subgroup").set_value("DRINKS").run()
    assert transaction_picker().options == ["9002"]
    app.selectbox(key="pos_demo_code_subgroup").set_value(None).run()
    for label, value in {"Amount · line 1": "17.50", "Check number": "DEMO-CHK",
                         "External transaction reference": "DEMO-REF", "Outlet name": "Demo",
                         "Posting description": "Fictional dinner"}.items():
        next(box for box in app.text_input if box.label == label).set_value(value)
    click("Run mock posting")
    click("Read folio")
    assert any("17.5" in str(table.value) for table in app.table)
    click("Preview full-check void")
    assert any('"postingQuantity": -1' in item.value for item in app.json)


def test_classification_and_property_specific_groups():
    def entry(code, subtype, *, group, kind="Revenue", inactive=False, revenue=True):
        classification = {"type": kind, "group": {"code": group}, "subgroup": {"code": group + "-SUB"}}
        if subtype is not None:
            classification["transactionType"] = {"code": subtype}
        return {"code": code, "classification": classification, "description": {"defaultText": "Food and Beverage"},
                "trxSetup": {"inactive": inactive, "revenue": revenue, "taxInclusive": False}}

    rows = code_rows({"transactionCodes": [
        entry("A1", "FoodAndBeverage", group="CUSTOM-01"),
        entry("B1", "FoodAndBeverage", group="BANQUETS-2"),
        entry("B2", "FoodAndBeverage", group="BANQUETS-2", inactive=True),
        entry("B3", "FoodAndBeverage", group="BANQUETS-2", inactive=None),
        entry("C1", "Lodging", group="BANQUETS-2"),
        entry("C2", "FoodAndBeverage", group="BANQUETS-2", kind="Payment"),
        entry("C3", "FoodAndBeverage", group="BANQUETS-2", revenue=False),
        entry("C4", "NonRevenue", group="BANQUETS-2"),
        entry("C5", None, group="BANQUETS-2"),
        entry("C6", "UnrecognizedVendorValue", group="BANQUETS-2"),
        {"code": "Z1", "description": "Food and Beverage", "trxSetup": {"inactive": False, "revenue": True}},
    ]})
    default = filter_codes(rows)
    assert [row["Transaction Code"] for row in default] == ["A1", "B1"]
    assert default[0]["Transaction Type"] == "FoodAndBeverage"
    assert "Tax inclusive: False" in default[0]["Tax Configuration"]
    assert [row["Transaction Code"] for row in filter_codes(rows, active_only=False, group="BANQUETS-2",
                                                             subgroup="BANQUETS-2-SUB", term="beverage")] == [
        "B1", "B2", "B3"]
    assert not rows[2]["Posting Eligibility"] and not rows[3]["Posting Eligibility"]
    assert [row["Transaction Code"] for row in filter_codes(rows, food_and_beverage=False)] == ["A1", "B1", "C1"]
    assert [row["Transaction Code"] for row in filter_codes(rows, term="a1")] == ["A1"]
    assert code_statistics(rows, default) == {"Total codes retrieved": 11, "Food and Beverage": 4,
                                              "Active Food and Beverage": 2, "Excluded codes": 9}


def test_uat_runner_outputs_aggregate_only(pos):
    report = validate_reads(pos, "demo-interface")
    operations = {row["Operation ID"] for row in report}
    assert operations == {"OAuth token", "getHotelReservations", "getReservationSummaries",
                          "getReservation", "getTransactionCodes", "getCashiers", "getFolio",
                          "getGuestsTransactions"}
    assert all(row["HTTP status"] == 200 for result in report for row in result["Requests"])
    assert all(result["Verdict"] == "PASS" and UUID(result["Correlation ID"]) for result in report)
    assert any(row["Sanitized result"].get("Leading zeros tested") for row in report)
    assert any(row["Sanitized result"].get("Multiple reservation IDs for exact room") for row in report)
    assert any(row["Sanitized result"].get("New reservation IDs present") for row in report)
    for private in ("0012", "70001", "Sample", "demo-interface", "fictional-token", "DEMO-POS-PRIVATE"):
        assert private not in str(report)
    assert [call.args[0] for call in pos.client.session.request.call_args_list] == (
        ["POST"] + ["GET"] * (pos.client.session.request.call_count - 1))
    catalog = next(result for result in report if result["Operation ID"] == "getTransactionCodes")
    assert catalog["Record count"] == 5
    assert catalog["Sanitized result"]["Inactive Food and Beverage"] == 1


def test_uat_runner_blocks_reads_after_denied_oauth(pos):
    response = MockResponse(403, {"message": "PRIVATE"})
    correlation = "101a2182-e250-45e1-b079-39ba67f2f028"
    response.headers["opc-request-id"] = correlation
    pos.client.session.request.return_value = response
    report = validate_reads(pos)
    oauth, *reads = report
    assert all(row["Verdict"] == "BLOCKED" and not row["Requests"] for row in reads)
    assert oauth["Verdict"] == "BLOCKED" and oauth["HTTP status"] == 403 and oauth["Correlation ID"] == correlation
    assert "subscription" in oauth["Error details"] and "PRIVATE" not in str(report)
    assert pos.client.session.request.call_count == 1


def test_uat_transport_blocks_writes_and_redirects(monkeypatch):
    base_request = Mock(return_value=MockResponse(200, {}))
    monkeypatch.setattr(requests.Session, "request", base_request)
    config = mock_client().config
    with ReadOnlyUATSession(config) as session:
        charges = config.gateway_url + "/csh/v1/hotels/DEMO/reservations/70001/charges"
        business_read = config.gateway_url + "/rsv/v1/hotels/DEMO/reservations"
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with pytest.raises(requests.RequestException, match="blocked"):
                session.request(method, charges)
        with pytest.raises(requests.RequestException, match="blocked"):
            session.request("GET", "https://elsewhere.invalid/rsv/v1/reservations")
        base_request.assert_not_called()
        session.request("POST", config.token_url, allow_redirects=True)
        session.request("GET", business_read, allow_redirects=True)
        assert [call.args for call in base_request.call_args_list] == [
            ("POST", config.token_url), ("GET", business_read)]
        assert all(call.kwargs["allow_redirects"] is False for call in base_request.call_args_list)
        assert session.sent == {"OAuth token POST": 1, "Business GET": 1}


def test_app_rest_transport_blocks_financial_methods(pos):
    client = pos.client
    charge_url = f"{client.config.gateway_url}/csh/v1/hotels/DEMO/reservations/70001/charges"
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        with pytest.raises(ConfigurationError, match="OAuth token POST only"):
            client._request(method, charge_url)
    client.config.token_url = charge_url
    with pytest.raises(ConfigurationError, match="OAuth token POST only"):
        client.authenticate()
    client.session.request.assert_not_called()


def test_eagle_live_banner_and_read_mode_on_loopback_with_mock_ohip(monkeypatch):
    from streamlit import config as streamlit_config

    transport = Mock(wraps=CashieringMockSession().request)
    monkeypatch.setattr(requests.Session, "request", transport)
    original_option = streamlit_config.get_option
    monkeypatch.setattr("cashiering_ui.st.get_option",
                        lambda key: "127.0.0.1" if key == "server.address" else original_option(key))
    config = Config(profile="eagle-aruba-uat", hotel_id="EAR", enterprise_id="EARE", chain_code="EARC",
                    environment="mtcu11ua", gateway_url="https://mtcu11ua.example",
                    token_url="https://mtcu11ua.example/oauth/v1/tokens", client_id="example-client",
                    client_secret="example-secret", app_key="example-key", scope="example-scope",
                    pos_read_enabled="true")
    monkeypatch.setattr(Config, "from_env", lambda profile="legacy": config)
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
    app.sidebar.selectbox[0].set_value("eagle-aruba-uat").run()
    app.sidebar.radio[0].set_value("Cashiering / POS").run()
    app.radio(key="pos_source").set_value("Configured property").run()
    transport.assert_not_called()
    assert not app.warning
    app.checkbox(key="pos_read_confirmation").check().run()
    assert [warning.value for warning in app.warning] == ["EAGLE ARUBA UAT — LIVE READ ONLY"]
    transport.assert_not_called()
    app.button(key="pos_property_fetch_codes").click().run()
    assert not app.exception and not app.error
    assert [entry.args[0] for entry in transport.call_args_list] == ["POST", "GET"]
    assert list(app.table[0].value["Transaction Type"]) == ["FoodAndBeverage", "FoodAndBeverage"]
