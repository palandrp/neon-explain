# Chat diagnostics

Use **Report a problem**, reproduce the error, then **Stop & send** and download
its JSON. Recording is opt-in and admin-readable, with Core's existing session
binding, quotas and retention. The report includes chat POST metadata.
The browser records the send action and fixed success/failure markers. HTTP
request IDs correlate the browser API event, report request and application log.

Each captured chat request has an `agent_gateway` object containing the stages
and their elapsed times, upstream HTTP status (or null before headers), transport
(`sse` or `json`), reply mode, activity counters, last progress time and outcome.
A failure contains its stage, a stable code, root exception class, optional errno,
and bounded stack locations (file basename, function and line only). Error codes
are derived from exception types and protocol conditions. Provider error messages
are discarded. An upstream 429 is distinguishable from an HTTP-200 SSE error;
the latter does not necessarily expose its provider cause.

The `agent_gateway.network` object records the configured host and port,
resolved IP addresses, TCP attempts with outcomes and durations, and the peer
IP after a successful connection. Address and attempt lists hold up to 16 entries.
Use a trusted channel when sharing reports containing internal network addresses.

The `explain.chat` operational JSON log records the stage trace and failure
code for chat requests, including requests outside a recording. Network
addresses are excluded. Find the event by request ID in `docker compose logs app`.
Core's `http.request` event records the final browser-facing HTTP status.

Example failure classifications: `dns_failure`, `connection_refused`,
`remote_disconnected`, `invalid_http_response`, `gateway_unauthorized`,
`gateway_rate_limited`, `invalid_json`, `gateway_stream_error`,
`missing_finish_reason`, `incomplete_stream`, `idle_timeout`, `total_timeout`.
Verify MCP operation results separately.

Chat messages, document content, context, prompt, credentials, raw gateway bodies,
reasoning text, tool arguments, tool IDs and exception messages are not stored in
these traces. Core can store only an exact developer-authored error string in
its response summary. The gateway and model provider have their own retention policies.

Core v0.1.5 includes component versions and a bounded error summary at the
start of the report. The recorder has a 15-minute lifetime and limits on
report size, requests and events. Reproduce short failures immediately after
starting capture. For requests that outlast the recording or exhaust its budget,
use the correlated operational log. The recorder skips chat progress polling.
Recording leaves the gateway connection and agent execution unchanged.
