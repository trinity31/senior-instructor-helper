# Cloudflare AI Gateway — request-scoped member OpenAI keys

## Deployed policy

Gateway ID: senior-instructor. The account ID and gateway bearer are private
server configuration in /home/hermes/projects/senior-instructor/.env (0600).
The member's existing encrypted OpenAI credential remains unchanged.

Native Hermes's OpenAI-compatible provider client uses:

```
base_url = https://gateway.ai.cloudflare.com/v1/<account-id>/senior-instructor/openai
Authorization: Bearer <current member's openai_api_key>
cf-aig-authorization: Bearer <operator gateway token>
cf-aig-collect-log: true
cf-aig-collect-log-payload: true
cf-aig-skip-cache: true
cf-aig-no-wholesale: true
cf-aig-max-attempts: 1
```

`openai_api_key` means the member credential supplied to the SDK's api_key
argument on each admitted turn; it is not an invented model JSON field.
Neither key is placed in the prompt or cf-aig-metadata. Metadata includes
application=senior-instructor and request_id=<server PreparationTurn UUID>.
The gateway token is separate from the internal job bearer and is delivered
to the isolated native worker only over its stdin pipe, not argv/environment
or a job file. Runtime key scans and response-echo rejection cover both secrets.

No provider keys were uploaded to Cloudflare's stored BYOK configuration.
No Unified Billing fallback or automatic direct-provider fallback is enabled.
Cache is skipped so member-scoped responses are not reused through shared cache.
The frontend discloses that request/response bodies are recorded on the gateway.
Cloudflare log retention and billing depend on the account's existing plan.

## Private configuration fields

- SENIOR_AI_GATEWAY_ENABLED=true
- SENIOR_AI_GATEWAY_ACCOUNT_ID=<exact account ID>
- SENIOR_AI_GATEWAY_ID=senior-instructor
- SENIOR_AI_GATEWAY_TOKEN=<private token; never put in chat/source/client variables>

Enabled but incomplete/invalid configuration fails closed. Explicitly disabled
local/test environments retain the original direct OpenAI mode. The localhost
synthetic constructor seam bypasses live credentials entirely; it is not an
HTTP or runtime environment endpoint override.

After replacing the gateway token in the private file, restart only:

```
systemctl --user restart senior-instructor-auth.service
```

The token originally supplied in chat should be rotated by the operator.
It was not repeated in reports, code, test evidence or docs.

## Actual verification

- Cloudflare user-token verification: HTTP 200, active=true.
- Gateway management GET: HTTP 403 / code 10000; the supplied token did not
  authorize gateway settings/log management readback. No permissions were
  broadened and no shared dashboard settings were changed.
- 51 offline tests passed, including routing, malformed config rejection, safe
  error classification and direct-mode regression; 37 auth/credential/conversation/browser tests passed.
- tests/verify_gateway_native.py exercised real native Hermes HTTP/agent calls
  against an explicit local synthetic gateway with two different member keys.
  Both requests had the correct distinct Authorization bearer, the same separate
  synthetic gateway bearer, logging/cache/billing policy and turn metadata;
  no keys appeared in model JSON or job files. No real inference was performed.
- The owned auth service was restarted; configuration readback matched the exact
  requested gateway route. Published HTTPS browser key/register/delete and
  conversation/privacy regressions passed with cleaned synthetic fixtures.
- Only registration metadata of the real member credential was checked; the
  member's saved key was not decrypted or used for an unsolicited paid probe.

Evidence: evidence/gateway-native/report.json and evidence/preparation-public/report.json.

The user's Cloudflare screenshot confirmed a persisted request/failure log:
HTTP 400 / unsupported_parameter / param=max_tokens. Thus gateway routing and
failure-log visibility are confirmed by user-provided evidence, while successful
model completion is still pending. The pinned engine selected legacy max_tokens
behind the proxy URL. The worker now uses the SDK NOT_GIVEN sentinel to omit
that field entirely and explicitly sends max_completion_tokens=6000. It does
not send max_tokens=null or both fields. The strict synthetic gateway reproduces
the exact 400 when max_tokens appears, and succeeds only with the correct field;
the real native HTTP wire was inspected for both member fixtures. Malformed
provider requests no longer get misreported as excessive user-input length.
The owned service was restarted and public login readiness returned HTTP 200.
No saved member key was used for a paid replay; the member can resubmit the
preserved draft. Prior failed history is retained, not rewritten as success.
Server-side management/log-list readback remains unavailable with the current
token; the operator can inspect the gateway's logs in their own dashboard.

Official references consulted:
- Cloudflare AI Gateway /usage/providers/openai/
- Cloudflare AI Gateway /configuration/authentication/
- Cloudflare AI Gateway /observability/logging/
- Cloudflare AI Gateway /glossary/ (no-wholesale, cache, retry, metadata headers)
