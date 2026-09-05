# Authentication Failures Runbook

## Overview
Auth failures span login rejections, token expiry, and session loss. Log signals include `password hash mismatch`, `JWT verification failed: token expired`, `Rate limit exceeded 429`, `SAML assertion validation failed`, and `Connection refused` to the session store.

## Token Refresh
`TokenService.refresh NPE at line 142` occurs when the refresh token is null after expiry or when JWT clock skew exceeds tolerance. Fix: add a null guard and return 401 to trigger the client re-login flow:

```java
if (refreshToken == null) {
    throw new UnauthorizedException("refresh token missing — re-login required");
}
```

Configure clock skew tolerance to 5m (`jwt.clockSkew=300`) and ensure NTP sync on all nodes.

## Session Store
`Connection refused to redis — cannot fetch session` or `Timeout while reading from redis` breaks auth even with valid tokens. The session cache is on the critical path. Follow `connection-refused.md#redis-failover` for Sentinel setup and add a database fallback for session reads.

Monitor `Session store latency p95`; alert if >500ms. A breach to 1200ms indicates redis pressure or network saturation.

## Rate Limiting
`429 Too Many Requests, bucket auth-login` signals brute-force or a misbehaving client. The bucket is IP-scoped with 20 attempts/min. Normal users should not hit this; if they do, check for a retry storm. Mitigation: use CAPTCHA after 5 failures and add jitter to client retries.

## SAML / SSO
`Audience restriction mismatch` means the IdP audience does not match the SP entity ID. Verify the SAML metadata URL and that the SP `entityId` equals the IdP-configured audience. Rotate certificates before expiry; alert 14 days prior.

## Password Handling
`password hash mismatch` at high volume may indicate a credential stuffing attack. Alert on >10 failures/min per IP and consider blocking at the WAF.
