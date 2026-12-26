# Changelog

All notable changes to `keykosh-sdk` are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.3.0] - 2026-12-26

### Security

- **Redirects no longer carry the token to another host.** Earlier releases followed any redirect
  and re-sent `Authorization` and `X-API-Token` to wherever it pointed. Redirects are now followed only to
  the same scheme, host and port, or from http to https on the same host. Any other redirect fails
  with `K2_REQUEST_FAILED`. If your base URL redirects to a different host, set `base_url` to the
  final address before upgrading.
- The SDK now uses its own `urllib` opener, so one set with `urllib.request.install_opener` no
  longer applies to it. Proxy environment variables still do.

### Added

- **Hot reload over an AWS STS workload identity.** `watch()` now subscribes to
  `POST /api/config/sts/{app}/{env}/stream` when the client authenticates with an STS identity.
  Previously it addressed the token-only stream path with no token, so every STS client logged
  `change stream unavailable (HTTP 401)` and silently degraded to polling at the cache TTL —
  5 minutes by default. Against a platform that predates the endpoint the SDK still degrades to
  polling, exactly as before.

### Changed

- The stream connect request is built **per connection attempt** rather than once, so every
  reconnect carries a newly signed `sts:GetCallerIdentity` envelope. A SigV4 signature is only
  minutes-fresh; reusing one would make reconnects fail after a few minutes of downtime.
- `hot_reload=True` combined with `offline=True` now warns at construction instead of being
  silently ignored until `watch()` is called. Offline still wins — there is no server to subscribe
  to — and it stays a warning rather than an error because nothing is lost.

## [1.2.0] - 2026-08-12

Cross-SDK parity: `K2_TOKEN_FILE` now works in all three K2 SDKs with identical semantics.
Purely additive — a variable the SDK previously ignored. Degraded-path logs also now name the
underlying transport failure instead of the error code alone.

### Added

- **`K2Error.outage_detail`** — a short `CODE: reason` string for logs, naming the underlying
  transport failure when there was one, and falling back to the bare code when there is none
  (a 5xx, say). The degraded paths — serving the local file, or reporting that the file was
  unusable — previously logged the code alone, and `K2_UNREACHABLE` covers a DNS failure, a
  refused connection and a TLS verification failure alike, so a certificate problem read as
  "unreachable" with nothing to tell a misconfiguration apart from a genuine outage.

- **`K2_TOKEN_FILE` / `token_file=`** — read the SDK token from a file instead of an environment
  variable, the `*_FILE` convention used by Docker secrets and Kubernetes secret mounts. The
  file is read **once at construction** and stripped of surrounding whitespace, since a mounted
  secret almost always ends in a newline. Credential precedence is
  `token=` → `K2_TOKEN` → `K2_TOKEN_FILE` → `K2_TOKEN_ENC`.
  This was previously documented as a language-neutral container pattern but implemented only
  in the Java SDK's Spring integration; a Python deployment following that guidance got a hard
  `K2_MISSING_TOKEN` at boot.
- **`K2ErrorCode.TOKEN_FILE_UNREADABLE`** (`K2_TOKEN_FILE_UNREADABLE`). A named file that is
  missing, unreadable, or empty once stripped raises it at construction, naming the path —
  never a silent fallthrough to "no token". The operator named a file; if it does not hold a
  token, that is the failure worth reporting, not the generic missing-token message it would
  otherwise become.

### Changed

- The `K2_MISSING_TOKEN` message now lists `K2_TOKEN_FILE` alongside `K2_TOKEN` and
  `K2_TOKEN_ENC`.

## [1.1.0] - 2026-08-03

Offline modes and hot reload, per `OFFLINE_AND_HOTRELOAD_DESIGN.md`. No server upgrade is
required: against an older platform the change stream 404s and `watch()` polls instead.

### Added

- **Hot reload** — `watch(env, handler)` subscribes to the platform's change stream over
  Server-Sent Events and fires when an admin edits config, with no polling. Runs on a daemon
  thread, reconnects with backoff, degrades to polling when a proxy strips SSE, and refreshes
  the local file on every push. Returns an unsubscribe callable.
- **Stable error codes** — every `K2Error` now carries a greppable `code`
  (`K2_UNREACHABLE`, `K2_FILE_APP_MISMATCH`, …) alongside `status_code`.
  `is_availability_error()` is now a function of the code.
- `K2_OFFLINE` / `K2_OFFLINE_CACHE` / `K2_HOT_RELOAD` / `K2_OFFLINE_MAX_AGE` environment
  wiring, and `K2ConfigStore` as the public local-file API.

### Changed

- **Zero runtime dependencies.** `cryptography` existed solely for the K2C1 cache's AES/HMAC;
  with the local file plaintext, the standard library covers everything.
- **The offline cache is now a plaintext, self-describing `k2config-<env>.json`** replacing
  the encrypted binary `K2C1` blob. It records its own org/app/env, so two apps sharing a
  directory fail with `K2_FILE_APP_MISMATCH` naming both instead of silently serving each
  other's config, and it can be read and hand-edited. `_k2.managed: false` takes ownership of
  a file and the SDK will never overwrite it.
  **The file holds secret values in clear — gitignore `k2config-*.json`.**
- The token-derived encryption keys are gone, so an STS workload identity (which has no
  static token) can keep an offline file for the first time.
- No hard TTL by default. K2C1's 24h expiry existed to bound how long secrets stayed usable on
  disk; with hot reload keeping the file current, refusing to boot during an outage is the
  worse failure. Set `K2_OFFLINE_MAX_AGE` to reinstate a limit.
- A read-only filesystem no longer breaks the app: a failed write is logged once as
  `K2_FILE_NOT_WRITABLE` and suppressed, never raised.

### Fixed

- During an outage, a local file that exists but **cannot be used** now raises its own
  diagnosis (`K2_FILE_APP_MISMATCH`, `K2_FILE_STALE`, `K2_FILE_MALFORMED`) instead of being
  downgraded to a WARN and reported as the generic — and untrue — "no offline file exists".

### Deprecated

- `K2_SOURCE` (use `K2_OFFLINE`) and `K2_CACHE_DIR` (use `K2_CONFIG_DIR`). Both still work for
  one minor release and log a warning.

### Removed

- `OfflineConfigCache`, `K2ConfigFileSource`, and the `K2C1` binary format. Legacy
  `~/.k2/cache/config-<env>.json.enc` files are unlinked on the first successful write.

## [1.0.0] - 2026-07-03

### Added

- Initial release of the KeyKosh (K2) Python SDK (`keykosh-sdk`, import package
  `keykosh`). Python 3.9+, single runtime dependency (`cryptography`); HTTP via
  the standard library.
- Token-scoped configuration reads against a self-hosted K2 platform:
  - `K2Client.get_configuration([env])` — full config for an environment
    (`GET /api/config/token/{env}/current`).
  - `K2Client.get_property(env, key)` / `get_string(env, key, default)` — single
    property (`GET /api/config/token/{env}/properties/{key}`).
  - `create_client(...)` / `K2Client.from_env(...)` bootstrap from
    `K2_BASE_URL` / `K2_TOKEN` / `K2_ENV`, with keyword overrides. `base_url` is
    required — no vendor default, no callback home.
- In-memory **TTL cache** (`cache_ttl_seconds`) via `get_cached_configuration()`;
  serves the last good value through a failed refresh.
- Encrypted **offline last-known-good cache** (`offline_cache=True` /
  `OfflineConfigCache`): AES-256-GCM encrypted, HMAC-SHA256 sealed, TTL-bounded,
  keys derived from the SDK token (token rotation invalidates snapshots). On-disk
  `K2C1` format is byte-compatible with the Java and Node SDKs. Honors the
  server-driven `offlineCacheAllowed` compatibility flag.
- `K2Configuration` typed accessors: `get_string` / `get_int` / `get_float` /
  `get_bool` / `has` / `to_dict`.
- `K2Error` with `status_code` and `is_availability_error()`; auth/not-found/host
  errors (401/403/404/421) always surface, transport failures and 5xx are
  offline-cache-eligible.
- `py.typed` marker — the package ships inline type hints (PEP 561).

[Unreleased]: https://github.com/k2platform/k2-sdk-python/compare/v1.3.0...HEAD
[1.3.0]: https://github.com/k2platform/k2-sdk-python/releases/tag/v1.3.0
[1.2.0]: https://github.com/k2platform/k2-sdk-python/releases/tag/v1.2.0
[1.1.0]: https://github.com/k2platform/k2-sdk-python/releases/tag/v1.1.0
[1.0.0]: https://github.com/k2platform/k2-sdk-python/releases/tag/v1.0.0
