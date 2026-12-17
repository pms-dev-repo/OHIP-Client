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

**Authorized, blocked at local profile validation.** The current local profile has the Eagle Aruba identifiers and chain code. The gateway URL, token URL, OAuth scope, client ID, client secret and application key are still unconfigured. Preflight sent **0 requests** and executed **0 financial writes**. Endpoint-specific UAT permissions remain unchecked.

| Operation | HTTP status | Response time | Sanitized live outcome |
| --- | --- | --- | --- |
| OAuth token | — | — | Configuration validation stopped before the token POST. |
| RSV `getHotelReservations` | — | — | In-house reservations, exact room search, leading zeros, shared rooms and pagination await successful OAuth and accessible test data. |
| RSV `getReservation` | — | — | Internal reservation ID and No Post checks await access and an in-house sample. |
| FOF `getReservationSummaries` | — | — | Front Office access and summaries await successful OAuth. |
| FOF Configuration `getTransactionCodes` | — | — | Property classification values, active flags, tax fields and live aggregate counts remain unverified. |
| FOF Configuration `getCashiers` | — | — | Directory access remains unverified. Confirm the integration application's cashier association when applicable. |
| CSH `getFolio` | — | — | Folio access and posted-transaction coverage await access and a qualifying reservation. |
| CSH `getGuestsTransactions` | — | — | Optional transaction access awaits an eligible reservation and authorized endpoint access. |

Oracle documents `classification.type = Revenue` and `classification.transactionType.code = FoodAndBeverage`. This classification is implemented and tested with arbitrary property group/subgroup identifiers. An actual Eagle Aruba classification value could only be confirmed from that property's response. [Oracle POS prerequisites](https://docs.oracle.com/en/industries/hospitality/integration-platform/pcpig/c_prerequisites.htm)

| Default filter statistics | Fictional demo | Eagle Aruba UAT |
| --- | ---: | --- |
| Total retrieved | 5 | Pending |
| Food and Beverage | 3 | Pending |
| Active Food and Beverage | 2 | Pending |
| Excluded | 3 | Pending |

The Phase 1B regression run reported **196 passed**. It covers the classification and filters, the shared simulator dataset, local diagnostics sanitation, the GET-only transport with its authentication exception, and financial simulation/preview.
