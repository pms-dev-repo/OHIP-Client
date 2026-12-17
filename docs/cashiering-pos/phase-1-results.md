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

**BLOCKED at local profile validation.** The local profile identifies `mtcu11ua`, enterprise `EARE`, hotel `EAR`, chain `EARC` and the OCIM client credentials grant. The requested Ashburn gateway could not be verified without the gateway URL. The workspace, previous project copies, local environment variables and private configuration sources yielded no additional settings associated with Eagle Aruba UAT. The local profile is Git-ignored.

Missing parameters

- `OHIP_GATEWAY_URL`
- `OHIP_TOKEN_URL`
- `OHIP_SCOPE`
- `OHIP_CLIENT_ID`
- `OHIP_CLIENT_SECRET`
- `OHIP_APP_KEY`

Executed `.venv\Scripts\python.exe validate_cashiering_uat.py --authorized`. The preflight returned before network activity. Totals were **0 OPERA Cloud GET requests**, **0 OAuth requests** and **0 financial writes**. Endpoint-specific access and any missing OHIP permissions remain unverified.

| Operation ID | HTTP method | HTTP status | Response time | Record count | Verdict | Correlation ID | Sanitized error details |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OAuth token | POST (authentication) | — | — | — | BLOCKED | — | Required local profile parameters are missing. |
| RSV `getHotelReservations` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |
| RSV `getReservation` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |
| FOF `getReservationSummaries` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |
| FOF Configuration `getTransactionCodes` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |
| FOF Configuration `getCashiers` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |
| CSH `getFolio` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |
| CSH `getGuestsTransactions` | GET | — | — | — | BLOCKED | — | Local profile preflight blocked OAuth. |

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

The Streamlit instance at [127.0.0.1:8520](http://127.0.0.1:8520) answered its health endpoint with HTTP 200 and bound to loopback. The ignored local profile has the read enable flag set. Live mode is gated by profile validation and operator confirmation. The Eagle Aruba live banner and catalog rendering passed with a mocked OHIP transport. Live UI results remain blocked by the missing local parameters. On a non-loopback server, the Cashiering / POS source selector offers Fictional Demo only.

The full suite reported **199 passed**. The tests cover status, timings and correlation metadata, blocking after a denied OAuth request, read-only transport enforcement, and financial simulation and preview.
