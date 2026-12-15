# Chat diagnostics

Use **Report a problem**, reproduce the error, then **Stop & send** and download
its JSON. Recording is opt-in and admin-readable, with Core's existing session
binding, quotas and retention. The chat POST is captured, not its message body.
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

The `explain.chat` operational JSON log contains the same metadata, including
when no recording is active. Find it by request ID in `docker compose logs app`.
Core's `http.request` event records the final browser-facing HTTP status.

Example failure classifications: `dns_failure`, `connection_refused`,
`remote_disconnected`, `invalid_http_response`, `gateway_unauthorized`,
`gateway_rate_limited`, `invalid_json`, `gateway_stream_error`,
`missing_finish_reason`, `incomplete_stream`, `idle_timeout`, `total_timeout`.
A completed transport is not proof that the agent's MCP operations succeeded.

Chat messages, document content, context, prompt, credentials, raw gateway bodies,
reasoning text, tool arguments, tool IDs and exception messages are not stored in
these traces. Core can store only an exact developer-authored error string in
its response summary. Numeric counters are not a transcript. A gateway/provider
may independently retain data according to its own configuration.

The diagnostic recorder still has Core's existing 15-minute lifetime and report
size/request/event limits. Reproduce short failures immediately after starting
capture. Long running requests can outlast a recording or consume its budget;
use the correlated operational log in that case. Chat progress polling is not
captured to avoid additional noise. No retry, connection reconfiguration, or
agent cancellation is triggered by recording.
