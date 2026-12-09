# Chat activity

The composer has two independent activity channels: decorative local animation
while a request is pending, and request-scoped gateway activity. The animation
is not a connectivity or completion signal. A single muted composer label
combines an ASCII face and a playful word with animated dots. Independent
shuffled bags avoid reusing a face or word before its pool is exhausted, even
across requests. The label changes every three seconds. Reduced motion keeps
a static label for the request; hidden views pause rotation. Real gateway phases
remain available in the history footer, tooltip and accessible status region.

An optional 32-character lowercase hexadecimal `request_id` in the existing
`POST /api/explain/chat` payload enables upstream OpenAI-compatible streaming.
The final browser response remains JSON. The local administrator who submitted
the request may poll `GET /api/explain/chat-progress?id=<request_id>`; the
response is `{"phase":"waiting|thinking|tools|working"}` (one enum value).
Only the current request is held in memory. A different account or request ID
returns `waiting`. The endpoint is unavailable in public mode.

`thinking` follows observed reasoning deltas, `tools` follows tool lifecycle
events, and `working` follows other observed activity. Unknown or absent events
do not manufacture progress. Tool names, arguments, previews, raw gateway
status messages and reasoning text are never returned by this endpoint.
The browser ignores late polling results and stops polling when its request
settles. Progress failures do not retry the agent command.

The bridge bounds SSE frame size, total bytes and request duration; a stream
must end with a successful `finish_reason` and `[DONE]`. Gateways returning
complete JSON are supported without a second request. Legacy callers omitting
`request_id` retain the non-streaming contract. In commands mode model-generated
text is discarded, including streamed text. The fixed receipt means the next
question can be entered, not that a particular catalog action was verified.

Acceptance: observe a long request with chat history open and closed, check
real tool activity when supported, switch sheets, then verify that animation,
polling and input lock all stop. Repeat with an error and a delayed response.
Verify both modes and reduced-motion settings on mobile and desktop.
