# Phase 1 validation results

The full repository suite passed in an isolated Python 3.12 virtual environment. The run used `.venv\Scripts\python.exe -m pytest -q` and reported **193 passed**.

| Check | Result | Evidence without property data |
| --- | --- | --- |
| Existing diagnostics and profile regressions | Passed | Full repository suite covers CLI, REST, UI, profile isolation and Streaming. |
| OCIM authentication | Passed with mock transport | Verified token POST, client credentials grant, enterprise ID and scope, bearer headers and cached token reuse. |
| Room inquiry | Passed with mock transport | In-house query, pagination, surname search, room `0012`, separate IDs for a shared room, and transfer to folio and posting. |
| Transaction codes and cashiers | Passed with mock transport | Active/inactive revenue candidates, tax properties and cashier discovery scoped by application user. |
| Posting restriction | Passed with mock transport | Confirmed clear, restricted and unknown states, including an explicit read for the selected reservation. |
| Folio inquiry | Passed with mock transport | Confirmed window balances, payment and reference projection, and visibility of a mock charge in the demo folio. |
| Posting and duplicate prevention | Passed in simulator | Multi-line acceptance, invalid amounts, rejected cashier, timeout after acceptance, reconciliation and duplicate blocking. |
| Reversal | Passed in preview | Required reconciliation on uncertain outcome. Preview retained original transaction numbers and reversed every line quantity. |
| Request safety and diagnostics | Passed | GET allowlist, authorization gate, synthetic 403 and sanitized Oracle code, UUID correlation, HTTP 204 and no financial HTTP request. |
| Published contract and Postman | Validated | Nine endpoints checked against the pinned Oracle specification, including required headers. Collection validated against Postman 2.1. Charge and void example bodies validated against the Oracle charge schema. |
| Eagle Aruba | Pending | The property has not authorized read-only testing for this purpose. No live token or hotel requests were executed. |

See the [endpoint validation matrix](integration-guide.md#endpoint-validation-matrix) and the [Phase 2 readiness report](phase-2-readiness.md) for property-specific requirements.

## Phase 1B — Eagle Aruba UAT

**BLOCKED at OCIM authentication.** The local Git-ignored profile is complete for `mtcu11ua`, enterprise `EARE`, hotel `EAR`, chain `EARC` and the Ashburn UAT gateway. The token endpoint was derived from that gateway using Oracle's documented `/oauth/v1/tokens` route. The configured OAuth grant and scope match the OCIM documentation. [Oracle token endpoint](https://docs.oracle.com/en/cloud/paas/application-integration/hospitality-adapter/troubleshoot-other-generic-errors.html)

The authorized validator and one authentication-only diagnostic each received **HTTP 401**. The diagnostic identified Oracle's application-authentication error. The status alone does not distinguish a client ID, client secret or application key mismatch. Confirm the matching OCIM client ID and secret and the application key assigned to Eagle Aruba UAT. Endpoint-specific OHIP permissions remain unverified. Totals were **0 OPERA Cloud GET requests**, **2 OAuth token requests** and **0 financial writes**. [Oracle OCIM troubleshooting](https://docs.oracle.com/en/industries/hospitality/integration-platform/ohipu/t_migrating_to_client_credentials_based_authentication_scheme_ocim.htm)

| Operation ID | HTTP method | HTTP status | Response time | Record count | Verdict | Correlation ID | Sanitized error details |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OAuth token | POST (authentication) | 401 | 765 ms | — | BLOCKED | `20535760-a097-4c94-917a-3b5776f411cd` | Authentication rejected. |
| OAuth token diagnostic | POST (authentication) | 401 | 503 ms | — | BLOCKED | `48931ad6-3dd9-4e55-8a6b-907ac9432e70` | Application authentication failed. |
| RSV `getHotelReservations` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |
| RSV `getReservation` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |
| FOF `getReservationSummaries` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |
| FOF Configuration `getTransactionCodes` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |
| FOF Configuration `getCashiers` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |
| CSH `getFolio` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |
| CSH `getGuestsTransactions` | GET | — | — | — | BLOCKED | — | OAuth failed before this operation. |

### Food and Beverage

Oracle documents `classification.type = Revenue` and `classification.transactionType.code = FoodAndBeverage`. The Eagle Aruba values for classification, active status, group/subgroup, taxes and posting eligibility require a property response. The Transaction Codes table and simulator share the filtered dataset. The simulator further limits selection to active posting candidates. [Oracle POS prerequisites](https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/c_prerequisites.htm)

| Default filter statistics | Fictional demo | Eagle Aruba UAT |
| --- | ---: | --- |
| Total transaction codes | 5 | Pending |
| Total Food and Beverage | 3 | Pending |
| Active Food and Beverage | 2 | Pending |
| Inactive Food and Beverage | 1 | Pending |
| Unclassified revenue codes | 0 | Pending |
| Excluded | 3 | Pending |

### Local UI and regression suite

The Streamlit instance at [127.0.0.1:8520](http://127.0.0.1:8520) answered its health endpoint with HTTP 200 and bound to loopback. The ignored local profile has the read enable flag set. Live mode is gated by profile validation and operator confirmation. The Eagle Aruba live banner and catalog rendering passed with a mocked OHIP transport. Live UI results remain blocked by the OCIM response. On a non-loopback server, the Cashiering / POS source selector offers Fictional Demo only.

The full suite reported **199 passed**. The tests cover status, timings and correlation metadata, blocking after a denied OAuth request, read-only transport enforcement, and financial simulation and preview.
