# Cashiering / POS developer handover

## Use the Phase 1 tool

Run the [existing Streamlit application](../../README.md) and select **Cashiering / POS**. Choose **Fictional demo** to walk through OAuth, room inquiry, transaction code and cashier discovery, folio retrieval, posting, reconciliation and reversal preview without an Oracle connection. The demo uses the normal REST client with an in-process mock transport.

For authorized property reads, select an existing hotel profile and set `OHIP_POS_READ_ENABLED=true` in its private environment configuration. The application also requires an operator confirmation for this specific purpose. The configured-property mode reuses the existing OAuth client and profile credentials. Use the existing Eagle Aruba profile for the first authorized check, with environment `mtcu11ua`, enterprise `EARE`, property `EAR`, chain `EARC` and the Ashburn gateway assigned by Oracle. The existing environment-based configuration can target another property such as Hotel Teclado when authorized credentials become available. Cashiering uses REST and requires no Streaming setup.

Room numbers remain strings. Where reservations share a room, select the guest and internal reservation ID. A blank No Post status means that the source did not supply a decision. Refresh the reservation in **Post Charges** before relying on that status. Load transaction codes and cashiers before preparing a charge. The folio view shows returned windows and postings. Use the window and offset controls when a window reports additional postings.

The financial simulator validates positive amounts, cashier ID, currency format, folio window, check number, opaque external reference and transaction codes. It supports multiple lines. The preview masks operator-entered free text. The request can be compared with the fictional exact payload in the collection. Folio verification of simulated charges is available in the fictional demo. In configured-property mode, the folio remains the property's read-only result.

## Food and Beverage transaction codes

The POS catalog defaults to active Food and Beverage revenue. It reads `classification.type` and `classification.transactionType.code` from `getTransactionCodes`. Oracle documents `Revenue` with `FoodAndBeverage` for the Food and Beverage subtype. The filter also excludes explicit non-revenue codes and treats absent or unfamiliar subtype metadata as unclassified. The group and subgroup codes are property-defined values used by the corresponding filters. [Oracle POS prerequisites and classification example](https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/c_prerequisites.htm)

Revenue status, active status and tax fields are shown as returned by OHIP. Search matches transaction code or description. Clearing Food and Beverage broadens the catalog to other explicitly classified revenue types. Clearing Active codes only includes inactive or unknown-status codes for inspection. The simulator uses the same filtered catalog and offers only active posting candidates. The Excluded codes counter counts retrieved codes outside the current view, including search and group filters.

## Local Eagle Aruba validation

Use `profiles/eagle-aruba-uat.env` on the local machine. Set the assigned gateway URL and OAuth token URL, OCIM client ID and secret, application key and scope. The profile identifies environment `mtcu11ua`, enterprise `EARE`, hotel `EAR` and chain `EARC`. Keep its credentials local and use the fictional demo in the public Streamlit deployment.

Run the authorized local diagnostic from the repository:

```powershell
.\.venv\Scripts\python.exe validate_cashiering_uat.py --authorized
```

The command sends only property GETs and authentication token POSTs. It emits operation IDs, HTTP status, response time, correlation IDs, aggregate record counts and a verdict for each check. Reservations and response bodies stay in local process memory. When the hotel supplies a cashier application user for OCIM, set the optional local process variable `OHIP_POS_CASHIER_APP_USER` to validate that association. Without it the cashier request checks directory discovery.

Start the local UI on loopback:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1 --server.port 8520
```

Select the Eagle Aruba profile and **Configured property** in Cashiering / POS. A complete profile with `OHIP_POS_READ_ENABLED=true` and operator confirmation enables the **EAGLE ARUBA UAT — LIVE READ ONLY** indicator. The configured-property mode is available only on a loopback-bound server. A public server offers Fictional Demo in this module.

## Authentication and access

Use the grant assigned to the environment. Eagle Aruba uses OCIM client credentials. Call the configured OAuth token URL with Basic authentication using the client ID and secret, `x-app-key`, `enterpriseId` and form fields `grant_type=client_credentials` and `scope=urn:opc:hgbu:ws:__myscopes__` as documented for OCIM. An SSD property instead uses the existing `password` grant with the provisioned integration username and password. For REST calls send `Authorization: Bearer …`, `x-app-key`, `x-hotelid` and `Accept: application/json`. Financial JSON examples additionally use `Content-Type: application/json`. A UUID `x-request-id` supports Oracle troubleshooting. [OCIM authentication](https://docs.oracle.com/en/industries/hospitality/integration-platform/ohipu/c_authenticating_to_oracle_hospitality_property_apis_ocim.htm) · [Oracle REST headers](https://docs.oracle.com/en/industries/hospitality/integration-platform/ohipu/c_calling_oracle_hospitality_property_apis_ocim.htm) · [OCIM and SSD migration guide](https://docs.oracle.com/en/industries/hospitality/integration-platform/ohipu/t_migrating_to_client_credentials_based_authentication_scheme_ocim.htm)

RSV, FOF, FOF Configuration and CSH identify API modules. Subscribe the application to the operations required by its workflow and obtain customer approval for the environment and hotel. Confirm the mapped cashier and any property roles or OPERA Controls separately. The public API specifications do not enumerate a universal hotel-side task or role matrix for the POS calls. A successful token response alone does not verify hotel or operation access.

## Endpoint validation matrix

Paths and operation IDs below were checked against Oracle's published Swagger 2.0 contract at commit `5ecefbfd1bb4765fc8248b1626b626492607a0a8`. The business workflow guide sometimes uses older labels. See the [Phase 1B results](phase-1-results.md#phase-1b--eagle-aruba-uat) for the local validation status. [Pinned Oracle specifications](https://github.com/oracle/hospitality-api-docs/tree/5ecefbfd1bb4765fc8248b1626b626492607a0a8/rest-api-specs/property/v1) · [Oracle POS prerequisites](https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/c_prerequisites.htm)

| Module and operation ID | Method and path | Inputs and response |
| --- | --- | --- |
| RSV `getHotelReservations` | GET `/rsv/v1/hotels/{hotelId}/reservations` | Used for inquiry. `searchType=InHouse`, optional `roomId` and `surname`, `limit`, `offset`, `fetchInstructions=Indicators`. `reservationsDetails.reservations.reservationInfo[]`, with `hasMore`. |
| RSV `getReservations` | GET `/rsv/v1/reservations` | Enterprise alternative. Send `hotelIds` to constrain it to the property plus the applicable inquiry filters. Same documented response schema as the property variant. |
| FOF `getReservationSummaries` | GET `/fof/v1/hotels/{hotelId}/reservationSummaries` | Alternative. Supports `searchType=InHouse`, `roomId`, `lastName`, `limit`, `offset`. Response `shortReservation`. |
| RSV `getReservation` | GET `/rsv/v1/hotels/{hotelId}/reservations/{reservationId}` | Uses repeated `fetchInstructions=Reservation` and `fetchInstructions=Indicators`. Inspect `reservations.reservation[].cashiering.billingPrivileges.postingRestriction`. |
| FOF Configuration `getTransactionCodes` | GET `/fof/config/v1/transactionCodes` | Required `hotelIds`; optional `includeInactive`, `transactionCodes`, group and subgroup codes, `description`. Response `hotelTransactionCodes.transactionCodes[]`. The distinct CSH operation of the same name lists transaction-code usage. |
| FOF Configuration `getCashiers` | GET `/fof/config/v1/cashierDetails/cashiers` | The workflow guide calls this `getCashierDetails`. Use `appUser`, `includeInactive`, `limit` up to 20 and `offset`. Response `cashiersDetails.cashiers[]`. |
| CSH `getFolio` | GET `/csh/v1/hotels/{hotelId}/reservations/{reservationId}/folios` | Equivalent guest folio read. Repeat `fetchInstructions` for `Windowbalances`, `Postings`, `Totalbalance`. Optional `folioWindowNo`, `limit`, `offset`. Response `folio.reservationFolioInformation.folioWindows[].folios[].postings[]`. |
| CSH `getGuestsTransactions` | GET `/csh/v1/hotels/{hotelId}/transactions` | Optional reconciliation alternative requiring `reservationList`. Supports `transactionNo`, `windowNo`, `checkNumberWildCard`, `referenceNumberWildCard`, dates and inclusion of generates. |
| CSH `postBillingCharges` | POST `/csh/v1/hotels/{hotelId}/reservations/{reservationId}/charges` | Required body `billingCharges`, successful `201 billingChargesDetails`. Payload contains `criteria.hotelId` and `criteria.charges[]` with each revenue `transactionCode`, numeric `price.amount`, `price.currencyCode` and assigned `cashierId`. See the fixture for line-level fields. |
| CSH `voidBillingCheckCharges` | DELETE `/csh/v1/hotels/{hotelId}/check/{checkNumber}/charges` | Spec also lists `revenueDate`, amount/currency, reservation and check identifiers, cashier and remark as optional query parameters. Success schema `status`. Confirm the property workflow and required selection criteria before adopting this operation. |

The published charge schema supports multiple charge lines in one request. Oracle sets amount precision per property. The simulator accepts up to three decimal places. Confirm the actual hotel's currency and decimal policy in UAT. Use the check number and `financialTransactionIdList[].id` for identifiers. The example maps the outlet and opaque POS ID into `postingReference` and the description into `postingRemark`. Routing and package allowance are explicitly off in the example. Confirm routing, package and generate behavior with the property before end-to-end validation. [Oracle POS workflow](https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/t_post_pos_to_the_guest_account.htm)

## Reversal procedure

Oracle documents a compensating `postBillingCharges` for a wrong-room POS check. Reconcile the original check first. Preview a complete offset against the original reservation with every original revenue line, original window, code, currency and check. The preview uses positive prices and negative quantities. Oracle's FAQ also documents negative price with positive quantity. Confirm the hotel's supported procedure, tax/generate effects, open folio and accounting date before execution. The separately specified billing-check DELETE is a candidate for further confirmation. Oracle also publishes a general transaction adjustment operation, `PUT /csh/v1/hotels/{hotelId}/transactions/adjust`, whose applicability to this POS workflow is unconfirmed. Re-read the original folio after the approved operation and reconcile the net effect before considering any repost to a different room. [Oracle POS posting FAQ](https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/c_faq.htm)

## Errors and duplicate prevention

- For HTTP 400, verify property, payload shape, revenue code, amount precision and cashier mapping. For 401, confirm the grant and credential configuration. For 403, check the application subscription, tenant approval and operation access. For 404, verify gateway, version, path, hotel and internal reservation ID. For 429, defer read attempts and honor gateway rate limits.
- Preserve status, elapsed time and correlation IDs. The POS UI allows recognized Oracle error-code identifiers and displays local messages. Free-text Oracle diagnostics are excluded because they can contain guest or configuration data.
- Reserve a unique, opaque POS transaction ID before dispatch. The simulator stores reference fingerprints in the property session and blocks repeating a reference after acceptance or an uncertain result. The application displays caller-generated request IDs when Oracle does not return a UUID correlation ID.
- For Phase 2, implement a durable atomic ledger keyed by property and POS reference and serialize concurrent submissions for that key. Store lifecycle status and the minimum identifiers needed for reconciliation. Oracle's external reference fields are useful search keys. Treat them as correlation values unless the subscribed operation explicitly guarantees idempotency.
- A timeout or ambiguous gateway error requires a folio or transaction search before any further attempt. When matching entries exist, confirm the original result and block resubmission. If there is no conclusive match, review with the hotel's cashier before authorizing a controlled retry. There is no automatic financial retry.

## Postman handover

Import the [collection](postman/cashiering-pos.postman_collection.json) and the [credential-free environment](postman/cashiering-pos.postman_environment.json). The guard skips the collection's reads and OAuth requests until `allow_ohip_reads` is set to `true` for the newly authorized target. The financial examples have a reserved `.invalid` host and the guard skips them. Use a Postman client that supports Vault and `pm.execution.skipRequest`. Use your assigned OAuth request and keep authentication artifacts in the local Vault. Supply Vault entries named `ohip-client-id`, `ohip-client-secret`, `ohip-app-key`, `ohip-access-token` and `ohip-cashier-app-user`. For SSD use `ohip-ssd-username` and `ohip-ssd-password` as well.

All guests, example reservations, codes, cashier IDs and checks in this package are fictional. Use local settings for any authorized requests and keep live responses and credentials out of shared Postman examples, exports, issue trackers and logs. Disable local client tracing when using live data.

## Hotel onboarding checklist

- Confirm the enterprise, hotel ID, chain, region, identity model and exact gateway/token URLs with the property.
- Obtain approval for the specific read-only purpose and verify the app key, client configuration, subscriptions and property access.
- Verify OAuth, active stays, surname and room search with shared rooms and leading zeros, and visibility of No Post flags.
- Confirm the cashier mapping and approved revenue codes for restaurant, bar, spa and gym outlets. Record currency precision, generate/tax configuration, check requirements and approved windows.
- Confirm folio and transaction read permissions, routing conventions and balance reconciliation procedures.
- Obtain separate financial approval for a dedicated UAT reservation and the documented reversal procedure before financial testing.
