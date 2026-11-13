# Product decisions

Interpretations of the spec and trade-offs, with the reason for each. Requirement IDs refer to
the FixFlow requirements v2.0.

## Identity, organizations and access (phase 2)

### One role per membership
A user can belong to several organizations (ROLE-02), but has exactly one role in each
membership. A person who needs to be both dispatcher and admin is simply made admin.
*Why:* each request then has one unambiguous role, which keeps every permission check simple
and testable. *Trade-off:* no combined roles within one org.

### Disabling staff happens per membership
There is no platform-wide admin (ORG-04), so an org admin can only disable the person's
membership in **their** organization:

- `get_org_context` re-checks the membership on every request, so access to that org ends
  immediately, even for an already open session.
- If the person has no active membership left anywhere, all their sessions are revoked and
  login is refused (`401 ACCOUNT_DISABLED`).
- Access to other organizations the person belongs to is not affected.
- The global switch `users.is_active` exists for operators only:
  `python -m app.cli set-user-active --email ... --active false` (also revokes sessions).

### Another organization looks like "not found"
A request with `X-Org-Id` of an org the user does not belong to, and any id of another org's
resource, gets `404`, the same answer as for a missing id. *Why:* no existence leak between
tenants. `403` is reserved for "same org, role not allowed".

### Sessions: opaque tokens, fixed 12-hour lifetime
Tokens are random (256 bit); only their SHA-256 hash is stored, so a database leak does not
expose usable sessions. Web receives an `httpOnly`, `SameSite=Lax` cookie, Android a bearer
token. Sessions expire 12 hours after login (`SESSION_TTL_HOURS`); there is no sliding renewal.
*Trade-off:* a technician on a long shift signs in again after 12 hours; in exchange a stolen
token has a bounded lifetime and the rule is easy to verify.

### CSRF protection without a separate token
Every org-scoped request must carry the custom `X-Org-Id` header. Browsers cannot add a custom
header cross-site without a CORS preflight, and the API only allows the origins in
`CORS_ORIGINS`. Login and logout have no org, so they reject requests whose `Origin` header is
present and not allowed. Allowed origins are the `CORS_ORIGINS` list plus the API's own origin
(scheme + the `Host` the browser used, e.g. `http://localhost:8000`), so Swagger UI at `/docs`
can sign in. No other site is added: a page on another host or port always sends an `Origin`
that differs from the API's `Host`.

### Login rate limit
Failed attempts are stored in `login_attempts`. Limits per window (default 15 min): 5 failures
per email, 20 per IP; then `429 RATE_LIMITED`, even with the correct password. Attempts for one
email are serialized with a PostgreSQL advisory lock, so parallel guesses across workers cannot
exceed the limit. Blocked attempts count as failures, so the lock-out lasts while an attack
continues. *Trade-off:* an attacker can temporarily lock a known email (accepted for a basic
limit; documented in KNOWN_LIMITATIONS).

### Account-level audit events go to the user's organizations
Failed logins, logouts and session revocations are not tied to one org. They are written into
every org where the user has an active membership (or, if none is active, every org they
belonged to), so each admin sees events of their own staff only. A failed login for an unknown
email is stored with `organization_id = NULL` and is not visible to any org admin.

### Admin cannot leave an org without an admin
Demoting or disabling the last active admin returns `409 LAST_ADMIN`. All active admin rows are
locked (`SELECT ... FOR UPDATE`) first, so two admins demoting each other at the same time
cannot both succeed.

### Adding an existing user to another org
`POST /admin/members` with the email of an existing account adds a membership only. The
account keeps its own name and password; the admin of one org cannot change them.

### Working hours
Stored as local wall-clock intervals per weekday (0 = Monday) in the org timezone; several
intervals per day are allowed (e.g. lunch break), a day without intervals is closed. Holidays are
local dates. The whole weekly schedule is replaced at once (`PUT`), which keeps validation of
overlaps in one place.

## Android app (phase 1b)

### API address: build-time default, editable in the app
The default comes from `--dart-define=API_BASE_URL=...`; without it the app uses
`http://10.0.2.2:8000` (the host machine as seen from the Android emulator). The settings screen
(gear icon) lets the user enter another `http(s)://host:port` address, e.g.
`http://localhost:8000` for a USB phone with `adb reverse tcp:8000 tcp:8000`. The value is kept
in `shared_preferences`; it is not a secret. *Why:* one APK works on the emulator and on a phone
without a rebuild (MOB-09).

### Plain HTTP only in debug builds
`android:usesCleartextTraffic="true"` is set only in `android/app/src/debug/AndroidManifest.xml`.
Release builds keep Android's default, which blocks plain HTTP.

### State management: Riverpod
All app state goes through Riverpod providers (`flutter_riverpod`). The HTTP client (`dio`) is a
provider that depends on the API address, so changing the address rebuilds the client and
re-runs dependent requests; tests replace it with a fake adapter.
