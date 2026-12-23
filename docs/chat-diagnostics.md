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

## Interruption and follow-ups

The local administrator can stop their current request with a CSRF-protected
POST to `/api/explain/chat-stop`. The browser request ID selects the in-flight
stream. The server closes the separate MCP turn before disconnecting. Changes
already committed are counted in the original request's `task_result`, with
status `cancelled`. Direct, untagged MCP calls are independent. A provider
can take time to detect a disconnect.

The tab sends `previous_id` alongside its bounded chat history. The process
keeps up to 128 owner-scoped receipts valid for one hour. They include message
fingerprints, the view identity, revision and fixed result metadata. They
contain no prompt or reply text. A new turn receives the verified previous
status, never an old lease. An explicit retry needs the original user message
in history and the same view and revision. Clearing history, reloading the
tab or restarting the app breaks the chain.

## Command outcomes

The latest gateway request carries a server-generated `chat_turn`. The agent
calls `get_display` with this field, then supplies it in each mutating MCP
call. The server records the probe and committed changes in the existing audit
table under `agent_turn`, keyed by the chat HTTP request ID. A tagged write and
its evidence commit in one transaction. No-op writes produce no mutation
evidence. Closing the turn prevents further tagged operations; abandoned turns
expire after 20 minutes. Standalone MCP operations remain independent.

`agent_gateway.task_result` records the reported marker, application status,
probe flag and committed change count. `TURN_COMPLETE` requires a successful
probe and at least one correlated change for status `changes_recorded`.
`NO_CHANGES` requires a probe and zero correlated changes. `TOOLS_UNAVAILABLE`,
`TURN_FAILED` and `CLARIFICATION_REQUIRED` have separate messages. Changes
followed by an incomplete or conflicting outcome produce `partial`.
Unknown or missing markers produce `invalid_outcome` unless changes were
recorded. The browser records `exChatOutcomeFailed` for unsuccessful outcomes.

The evidence identifies committed operations; semantic correctness and the
requested target still require inspection. Untagged operations are excluded
from the evidence. Reload the agent's MCP registry after updating tool schemas.
This contract applies to commands mode; dialogue keeps its existing replies.

For a normalized browser request, `agent_gateway.display_context` records
`mode`, `view_present`, `shared_present`, `same_revision` and
`non_english_source_open` at submission. A local preview can be present while
the shared selection is empty or points elsewhere. The later `task_result.probe`
confirms a tagged display read even when that read returned an empty selection.
When available, `first_probe_present` indicates whether the first tagged MCP
read returned a selection. A later display change does not overwrite it.

`task_result.save_rejections` lists distinct categories observed during tagged
catalog saves after rollback. These include `canonical_language_change_blocked`,
`save_conflict`, `save_validation_failed` and `save_reference_missing`.
Only the first code identifies the source language guard. For a single non-English
source, open it and explicitly request an English canonical version. The
agent must use `promote_to_english`. Existing families need operator review. A rejected attempt can
precede a successful retry. Rejections never count as changes. Evidence is
best effort and excludes untagged calls, invalid RPC arguments and tool errors
outside catalog saves.

HTTP 200 and gateway outcome `completed` describe transport completion. Inspect
`task_result.status` for the command result. A marker alone cannot establish why
the agent stopped.

Chat messages, document content, document IDs, prompts, credentials, raw gateway bodies,
reasoning text, tool arguments, tool IDs and exception messages are not stored in
these traces. Core can store only an exact developer-authored error string in
its response summary. The gateway and model provider have their own retention policies.

Core v0.1.5 includes component versions and a bounded error summary at the
start of the report. The recorder has a 15-minute lifetime and limits on
report size, requests and events. Reproduce short failures immediately after
starting capture. For requests that outlast the recording or exhaust its budget,
use the correlated operational log. The recorder skips chat progress polling.
Recording leaves the gateway connection and agent execution unchanged.
