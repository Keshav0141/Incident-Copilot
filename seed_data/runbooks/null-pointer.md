# Null Pointer Exception Runbook

## Overview
`NullPointerException` (NPE) is the most common runtime failure in JVM services. Typical log signatures include `java.lang.NullPointerException at com.acme.*` and `Cannot invoke ... because ... is null`. Root causes are missing null guards, uninitialized fields, and upstream payloads omitting optional fields.

## Defensive Checks
Always guard dereferences of nullable fields, especially data from external payloads (Stripe webhooks, inventory responses). Example fix for `StripeAdapter.parseResponse` (see issue #47):

```java
if (invoice == null) {
    log.warn("invoice is null for payment {} — returning early", paymentId);
    return;
}
invoice.getAmount(); // safe now
```

Similarly guard `PricingEngine.calculate` when `priceRule` is null (issue #43): fall back to a default pricing rule rather than throwing.

## Common Sites
- `TokenService.refresh:142` — refresh token null after expiry (see `authentication-failures.md#token-refresh`).
- `OrderValidator.validate:67` -> `PricingEngine.calculate:112` — `priceRule` null for new product categories.
- `StripeAdapter.parseResponse:89` — `invoice` null on refund webhooks.
- `EmailTemplate.render:51` — template variable null when user profile incomplete.
- `PushService.send:74` — device token null for logged-out users.

## Testing
Add null-case unit tests for every service method that dereferences a field. Use `@Nullable` annotations and enable NullAway or similar static analysis in CI.

## Alerting
NPEs should trigger an error-rate alert if >5/min per service. Correlate with recent deploys — a new NPE after a deploy is likely a missing guard on a new field.

## Fix Pattern
1. Identify the nullable field from the stack trace line number.
2. Add a guard with a meaningful warning log including the entity ID.
3. Decide fallback: default value, early return, or 4xx to caller. Never silently swallow without logging.
