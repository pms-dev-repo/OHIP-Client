"""Streamlit page for the Phase 1 Cashiering / POS workflow."""
import streamlit as st

from cashiering import (
    AUTHORIZED_WRITES, ENDPOINTS, FOLIO_FETCH, PAGE_SIZE, POS_GUIDE, SPEC, Cashiering,
    cashier_rows, charge_payload, code_rows, code_statistics, filter_codes, folio_rows, restriction,
    room_query, room_rows, safe_preview, write_enable_requested,
)
from cashiering_mock import mock_client
from config import ConfigurationError

TABS = ("Room Inquiry", "Transaction Codes", "Cashiers", "Guest Folio",
        "Post Charges", "Charge Reversal", "Transaction History", "API Documentation")
CODE_COLUMNS = ("Transaction Code", "Description", "Transaction Type", "Revenue Group", "Revenue Subgroup",
                "Active", "Tax Configuration", "Posting Eligibility")
ACTIVE_LABELS = {True: "Active", False: "Inactive", None: "Unknown"}


def render(get_client):
    st.info("Phase 1 • Read-only OHIP access • Financial simulations")
    sources = ["Fictional demo"]
    if st.get_option("server.address") in ("127.0.0.1", "::1", "localhost"):
        sources.append("Configured property")
    mode = st.radio("Data source", sources, horizontal=True, key="pos_source")
    demo = mode == "Fictional demo"
    prefix = "pos_demo" if demo else "pos_property"
    if demo:
        if prefix not in st.session_state:
            st.session_state[prefix] = {"service": Cashiering(mock_client(), authorized_reads=True, environment="Mock")}
    else:
        try:
            client = get_client(st)
        except ValueError:
            st.error("Load the selected hotel's local OHIP configuration.")
            return
        if client.config.pos_read_enabled != "true":
            st.warning("An authorized administrator must set OHIP_POS_READ_ENABLED=true for this property.")
            return
        try:
            client.config.validate(api=True)
        except ConfigurationError as exc:
            st.error(str(exc))
            return
        except ValueError:
            st.error("The profile contains an invalid URL.")
            return
        eagle_aruba = client.config.profile == "eagle-aruba-uat"
        if eagle_aruba and client.config.chain_code != "EARC":
            st.error("The Eagle Aruba UAT profile must identify chain EARC.")
            return
        if not st.checkbox("I confirm this property has authorized Cashiering / POS read-only testing.",
                           key="pos_read_confirmation"):
            return
        if eagle_aruba:
            st.warning("EAGLE ARUBA UAT — LIVE READ ONLY")
        if prefix not in st.session_state:
            st.session_state[prefix] = {"service": Cashiering(
                client, authorized_reads=True, environment=client.config.environment)}
        if AUTHORIZED_WRITES and client.config.pos_write_enabled == "true" and client.config.pos_uat == "true":
            approved = st.checkbox("I confirm this UAT property has separately authorized financial testing.",
                                   key="pos_write_confirmation")
            if write_enable_requested(configured=True, authorized_uat=True, confirmed=approved):
                st.info("UAT write prerequisites acknowledged. Financial actions run in simulation.")
    state = st.session_state[prefix]
    service = state["service"]
    st.caption(f"{service.environment} • {service.hotel}")
    if st.button("Test OAuth", key=prefix + "_oauth"):
        try:
            record = service.authenticate()
            st.success("OAuth succeeded." if record["HTTP status"] else "Existing OAuth token is valid.")
        except ValueError as exc:
            st.error(str(exc))
    tabs = st.tabs(TABS)
    handlers = (room_inquiry, transaction_codes, cashiers, folio, post_charges, reversal, history, docs)
    for tab, handler in zip(tabs, handlers):
        with tab:
            try:
                handler(state, service, prefix, demo)
            except ValueError as exc:
                st.error(str(exc))
            except (TypeError, KeyError, AttributeError):
                st.error("Unexpected response structure. Check the property's subscribed API version.")


def read(service, operation, params=None, reservation=""):
    with st.spinner("Requesting data…"):
        return service.read(operation, params, reservation)


def room_inquiry(state, service, key, demo):
    with st.form(key + "_room_search"):
        cols = st.columns(2)
        room = cols[0].text_input("Room number")
        surname = cols[1].text_input("Guest surname")
        submitted = st.form_submit_button("Find in-house reservations")
    offset = state.get("room_offset", 0)
    cols = st.columns(2)
    prev = cols[0].button("Previous rooms", disabled=offset == 0, key=key + "_room_prev")
    more = cols[1].button("Next rooms", disabled=not state.get("room_more"), key=key + "_room_next")
    if submitted or prev or more:
        if submitted:
            state["room_filters"] = (room, surname)
        level = 0 if submitted else offset + (-PAGE_SIZE if prev else PAGE_SIZE)
        state.pop("rooms", None)
        state["room_more"] = False
        rows, has_more = room_rows(read(service, "getHotelReservations", room_query(*state["room_filters"], level)))
        state.update(rooms=rows, room_offset=level, room_more=has_more)
        st.rerun()
    if "rooms" not in state:
        return
    rows = state["rooms"]
    st.caption(f"Page {offset // PAGE_SIZE + 1} • {len(rows)} reservations")
    if not rows:
        st.info("No in-house reservations matched.")
        return
    st.table(rows)
    options = {row["Reservation ID"]: row for row in rows if row["Reservation ID"]}
    selected = st.selectbox("Reservation for folio and posting", options, index=None,
                            format_func=lambda rid: f"{options[rid]['Room']} • {options[rid]['Guest']} • {rid}",
                            key=key + "_reservation_choice")
    if st.button("Use this reservation", disabled=selected is None, key=key + "_use_reservation"):
        state["selected"] = options[selected].copy()
        state.pop("folio", None)
        state.pop("preview", None)
    if state.get("selected"):
        st.caption("Selected reservation " + state["selected"]["Reservation ID"])
    st.caption("Each reservation in a shared room has its own ID. A blank No Post value means unavailable.")


def transaction_codes(state, service, key, demo):
    state["filtered_codes"] = []
    if st.button("Load transaction codes", key=key + "_fetch_codes"):
        state.pop("codes", None)
        state["codes"] = code_rows(read(service, "getTransactionCodes",
                                      {"hotelIds": service.hotel, "includeInactive": "true"}))
    if "codes" not in state:
        return
    codes = state["codes"]
    toggles = st.columns(2)
    food_and_beverage = toggles[0].checkbox("Food and Beverage", value=True, key=key + "_fb_only")
    active_only = toggles[1].checkbox("Active codes only", value=True, key=key + "_active_only")
    scoped = filter_codes(codes, food_and_beverage=food_and_beverage, active_only=active_only)
    cols = st.columns(3)
    term = cols[0].text_input("Search code or description", key=key + "_code_term")
    groups = sorted({row["Revenue Group"] for row in scoped if row["Revenue Group"]})
    group = cols[1].selectbox("Revenue group", [None] + groups, format_func=lambda x: x or "All",
                              key=key + "_code_group")
    subgroups = sorted({row["Revenue Subgroup"] for row in scoped if row["Revenue Subgroup"]
                        and (group is None or row["Revenue Group"] == group)})
    subgroup = cols[2].selectbox("Revenue subgroup", [None] + subgroups, format_func=lambda x: x or "All",
                                 key=key + "_code_subgroup")
    visible = filter_codes(scoped, food_and_beverage=False, active_only=False,
                           term=term, group=group, subgroup=subgroup)
    state["filtered_codes"] = visible
    stats = code_statistics(codes, visible)
    for col, (label, value) in zip(st.columns(len(stats)), stats.items()):
        col.metric(label, value)
    unclassified = sum(row["Unclassified Revenue"] for row in codes)
    if unclassified:
        st.caption(f"{unclassified} revenue codes with unavailable or unrecognized transaction types are excluded.")
    st.caption("Posting eligibility is based on returned configuration. Confirm interface eligibility with the hotel.")
    if visible:
        st.table([{("Active Status" if field == "Active" else field):
                   (ACTIVE_LABELS[row[field]] if field == "Active" else row[field])
                   for field in CODE_COLUMNS} for row in visible])
    else:
        st.info("No transaction codes matched.")


def cashiers(state, service, key, demo):
    with st.form(key + "_cashier_search"):
        app_user = st.text_input("OPERA integration application user", value="demo-interface" if demo else "")
        submitted = st.form_submit_button("Find assigned cashiers")
    offset = state.get("cashier_offset", 0)
    cols = st.columns(2)
    prev = cols[0].button("Previous cashiers", disabled=offset == 0, key=key + "_cashier_prev")
    more = cols[1].button("Next cashiers", disabled=not state.get("cashier_more"), key=key + "_cashier_next")
    if submitted or prev or more:
        state.pop("cashiers", None)
        state["cashier_more"] = False
        if submitted:
            if not app_user.strip():
                raise ValueError("Enter the integration user provisioned in OPERA.")
            state["cashier_user"] = app_user.strip()
        level = 0 if submitted else offset + (-PAGE_SIZE if prev else PAGE_SIZE)
        data = read(service, "getCashiers", {"appUser": state["cashier_user"], "includeInactive": "true",
                                            "limit": PAGE_SIZE, "offset": level})
        state.update(cashiers=cashier_rows(data), cashier_more=data.get("hasMore") is True, cashier_offset=level)
        st.rerun()
    st.caption("Oracle requires a cashier ID assigned to the integration user on each POS charge.")
    if "cashiers" in state:
        if state["cashiers"]:
            st.table(state["cashiers"])
        else:
            st.info("No assigned cashiers on this page.")


def selected_reservation(state):
    selected = state.get("selected")
    if not selected:
        st.info("Select a reservation in Room Inquiry.")
        return None
    st.text(f"{selected['Guest']} • Room {selected['Room']} • Reservation {selected['Reservation ID']}")
    return selected


def folio(state, service, key, demo):
    selected = selected_reservation(state)
    if not selected:
        return
    rid = selected["Reservation ID"]
    cols = st.columns(2)
    window = cols[0].number_input("Folio window (0 for all)", 0, 8, 0, key=key + "_folio_window")
    offset = cols[1].number_input("Posting offset", 0, value=0, step=PAGE_SIZE, key=key + "_folio_offset")
    query = (window, offset if window else 0)
    if st.button("Read folio", key=key + "_read_folio"):
        state.pop("folio", None)
        params = {"fetchInstructions": FOLIO_FETCH}
        if window:
            params.update(folioWindowNo=window, limit=PAGE_SIZE, offset=offset)
        state["folio"] = folio_rows(read(service, "getFolio", params, rid))
        state["folio_query"] = query
    if "folio" not in state or state.get("folio_query") != query:
        return
    windows, postings = state["folio"]
    if demo:
        windows, postings = service.mock_folio(rid, list(windows), list(postings))
        if window:
            windows = [row for row in windows if row["Window"] == window]
            postings = [row for row in postings if row["Window"] == window][offset:offset + PAGE_SIZE]
    if windows:
        st.table(windows)
    else:
        st.info("No folio windows returned.")
    if postings:
        st.table(postings)
    else:
        st.info("No posted transactions returned.")


def post_charges(state, service, key, demo):
    selected = selected_reservation(state)
    if not selected:
        return
    rid = selected["Reservation ID"]
    if st.button("Refresh posting restrictions", key=key + "_restriction"):
        state.pop("preview", None)
        selected["No Post"] = None
        response = read(service, "getReservation", {"fetchInstructions": ["Reservation", "Indicators"]}, rid)
        rows = response.get("reservations", {}).get("reservation", [])
        if rows:
            selected["No Post"] = restriction(rows[0])
            selected["Status"] = rows[0].get("reservationStatus")
            current = rows[0].get("roomStay", {}).get("currentRoomInfo", {})
            selected["Room"] = current.get("roomId", selected["Room"])
    status = {True: "Restricted", False: "Clear", None: "Unavailable"}[selected["No Post"]]
    st.caption(f"Posting restriction • {status}")
    codes = [row["Transaction Code"] for row in state.get("filtered_codes", [])
             if row["Transaction Code"] and row["Posting Eligibility"]]
    assigned = [row for row in state.get("cashiers", [])
                if row["Active"] is True and row["Cashier ID"] and
                row["Reserved property"] in (None, "", service.hotel)]
    if not codes or not assigned:
        st.info("Choose eligible transaction codes in the Transaction Codes tab and load assigned active cashiers.")
        return
    line_count = st.number_input("Charge lines", 1, 50, 1, key=key + "_lines")
    with st.form(key + "_post"):
        cols = st.columns(3)
        cashier = cols[0].selectbox("Cashier ID", [int(row["Cashier ID"]) for row in assigned])
        currency = cols[1].text_input("Currency", value="USD" if demo else "")
        window = cols[2].number_input("Posting window", 1, 8, 1)
        lines = []
        for index in range(line_count):
            left, right = st.columns(2)
            lines.append((left.selectbox(f"Transaction code · line {index + 1}", codes),
                          right.text_input(f"Amount · line {index + 1}")))
        cols = st.columns(2)
        check = cols[0].text_input("Check number")
        reference = cols[1].text_input("External transaction reference", help="Use an opaque POS identifier.")
        outlet = cols[0].text_input("Outlet name")
        description = cols[1].text_input("Posting description")
        outcome = st.selectbox("Mock response", ["Accepted", "Timeout after acceptance", "Oracle rejection"])
        preview = st.form_submit_button("Validate and preview")
        submit = st.form_submit_button("Run mock posting")
    if preview or submit:
        state.pop("preview", None)
        payload = charge_payload(service.hotel, selected, cashier, lines, currency.strip().upper(),
                                 check.strip(), reference.strip(), outlet.strip(), description.strip(), window)
        response = service.mock_post(rid, payload, reference.strip(), outcome, folio_visible=demo) if submit else None
        state["preview"] = (safe_preview(payload), response)
    if "preview" in state:
        payload, response = state["preview"]
        st.caption("Sanitized JSON payload • free-text fields are masked")
        st.json(payload)
        if response:
            st.caption("Sanitized simulated response and timing")
            st.json(response)


def reversal(state, service, key, demo):
    st.info("Preview only. Oracle documents a compensating charge for a wrong-room POS check. "
            "Use the original check, reservation, window and all original lines.")
    if not service.posted:
        st.caption("Simulate a charge to preview its full-check void.")
        return
    reference = st.selectbox("Mock posting reference (fingerprint)", list(service.posted),
                             format_func=lambda value: value[:12], key=key + "_void_ref")
    if service.posted[reference]["uncertain"]:
        st.warning("The outcome is uncertain. Reconcile the simulated folio before further action.")
        if st.button("Reconcile mock charge", key=key + "_reconcile"):
            service.mock_check(reference)
            st.rerun()
        return
    if st.button("Preview full-check void", key=key + "_reverse"):
        preview, result = service.preview_void(reference)
        st.json(preview)
        st.json(result)


def history(state, service, key, demo):
    st.caption("Session-only history. External references appear as fingerprints.")
    if service.history:
        st.table(list(reversed(service.history)))
    else:
        st.info("No Cashiering / POS operations recorded.")


def docs(state, service, key, demo):
    st.table([dict(zip(("Method", "Operation ID", "Path", "Purpose"), row)) for row in ENDPOINTS])
    st.markdown(f"[Pinned Oracle API specs]({SPEC}) · [Oracle POS posting guide]({POS_GUIDE})")
    st.caption("Authorization uses the configured OAuth grant. RSV, FOF, FOF Configuration and CSH are API subscriptions.")
