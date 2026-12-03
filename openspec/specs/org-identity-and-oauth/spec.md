# org-identity-and-oauth Specification

## Purpose
This capability covers who a caller is on a PrivacyFence organization server: how people sign in through the organization's OpenID Connect identity provider (or, in single-user mode, with a setup code and a passkey), how each person becomes an isolated principal with admin status and allowed-domain checks, how organization-wide auto-accept rules sit beside a person's own rules, how MCP clients obtain access through PrivacyFence's own OAuth authorization server with a consent page, and how PrivacyFence can itself act as an OpenID Connect provider for named web apps.

## Requirements

### Requirement: Identity provider discovery and ID token verification
The system SHALL discover the organization's identity provider from its issuer's OpenID discovery document and SHALL verify every ID token, accepting no token that fails any check.

#### Scenario: Discovery document shape
- **WHEN** the discovery document is not a JSON object, or lacks the issuer, authorization, token or key-set field
- **THEN** configuration is refused

#### Scenario: Https endpoints required
- **WHEN** the issuer or a discovered authorization, token or key-set endpoint is not https and the documented local-development override variable is not set
- **THEN** configuration is refused

#### Scenario: Trailing slash ignored
- **WHEN** the discovered issuer differs from the configured one only by a trailing slash
- **THEN** the issuer is accepted as matching

#### Scenario: ID token checks
- **WHEN** an ID token is verified
- **THEN** its signature (RS256 or ES256), audience, issuer, expiry, issued-at, subject and nonce are all checked

#### Scenario: Authorization request protections
- **WHEN** an authorization request is sent to the identity provider
- **THEN** it carries a PKCE S256 challenge and a nonce

#### Scenario: No identity provider configured
- **WHEN** the identity provider section has no issuer or no client id
- **THEN** no identity provider is configured

#### Scenario: Mismatched issuer refused
- **WHEN** the discovery document names a different issuer than the configured one
- **THEN** configuration fails with an error and the document is not trusted

#### Scenario: Plain-http issuer refused
- **WHEN** the issuer is not https and the development override is not set
- **THEN** configuration fails

#### Scenario: Bad ID token rejected
- **WHEN** an ID token has the wrong audience, wrong issuer, an expired time, a mismatched nonce, no subject or a signature from another key
- **THEN** verification fails

### Requirement: Per-person principals and isolation
The system SHALL turn verified ID token claims into one principal per person, keyed by an opaque safe id derived from the `sub` claim, and SHALL keep per-person state separately for each principal.

#### Scenario: Labels only
- **WHEN** a principal is created from claims
- **THEN** email and display name (the name claim, else the preferred username, else the email, else the subject) are used only as labels

#### Scenario: Reserved or prefixed subject
- **WHEN** a subject equals a reserved id (`local`, `single-user`) or starts with `os-`
- **THEN** it is replaced by a hashed id so a person never lands in another's data

#### Scenario: Per-person state
- **WHEN** state such as rules, audit log, filters or caches is kept
- **THEN** it is kept separately for each principal

#### Scenario: Outside a request
- **WHEN** code runs outside any request
- **THEN** it acts as the default local principal

#### Scenario: Unauthenticated organization request
- **WHEN** an unauthenticated request reaches an organization server
- **THEN** it acts as a distinct anonymous principal

#### Scenario: Missing subject
- **WHEN** an ID token has no subject
- **THEN** no principal is created and an error is raised

#### Scenario: Reserved subject hashed
- **WHEN** a token's subject is `local`
- **THEN** the principal id is a hashed id and not `local`

#### Scenario: Two people, two audit directories
- **WHEN** two principals each record an audit entry
- **THEN** the entries land in different audit directories and different logger instances

### Requirement: Admin by email list or group claim
The system SHALL mark a principal as administrator when the configured admin group claim contains a configured admin group value, or when the token's email is verified and matches the configured admin email list.

#### Scenario: Bare string group claim
- **WHEN** the admin group claim is a bare string equal to a configured admin group value
- **THEN** it counts as one group and the principal is an administrator

#### Scenario: Email list match
- **WHEN** the token's email is verified and equals, after trimming and ASCII lower-casing, an address in the configured admin email list
- **THEN** the principal is an administrator

#### Scenario: Nothing configured
- **WHEN** there is no admin claim and no admin list
- **THEN** nobody is an administrator

#### Scenario: Malformed addresses
- **WHEN** an address is non-ASCII, non-string or malformed
- **THEN** it never matches

#### Scenario: Trust unverified email setting
- **WHEN** the "trust unverified email" setting is on
- **THEN** it never makes an email admin

#### Scenario: Google issuer
- **WHEN** the issuer is Google's own
- **THEN** the admin address must also belong to the token's Workspace-domain claim

#### Scenario: Group claim grants admin
- **WHEN** the token's configured group claim includes a configured admin group
- **THEN** the principal is an administrator

#### Scenario: Unverified email is not admin
- **WHEN** a listed address arrives with email_verified false or missing
- **THEN** the principal is not an administrator

#### Scenario: Look-alike address
- **WHEN** an address contains a non-ASCII character that lower-cases to a listed letter
- **THEN** it does not match the admin list

### Requirement: Allowed domains and required groups at sign-in
The system SHALL, when the organization's authorization policy is enabled, admit a signed-in person only if their email domain and, where configured, their groups satisfy the policy, and SHALL refuse everyone else.

#### Scenario: Domain and verification rule
- **WHEN** the policy is enabled
- **THEN** a person is admitted only if their email domain is in the allowed domains with a verified address, or the identity provider is configured to trust unverified addresses

#### Scenario: Required groups rule
- **WHEN** required groups are configured
- **THEN** the person is admitted only if the token's group claim contains at least one of them

#### Scenario: Generic failure
- **WHEN** an otherwise authenticated person fails the policy
- **THEN** the person is refused and the browser or OAuth client sees only a generic failure

#### Scenario: Policy disabled
- **WHEN** the policy is disabled
- **THEN** everyone the identity provider authenticated is admitted

#### Scenario: Built-in Google sign-in admits few
- **WHEN** a person signs in through the built-in Google sign-in
- **THEN** only a verified address is admitted whose Workspace-domain claim equals its own domain, that is either a listed admin or in an allowed domain, and whose domain is proven for this server

#### Scenario: Disallowed domain
- **WHEN** the policy lists allowed domains and a person's email is in another domain
- **THEN** sign-in is refused

#### Scenario: Required group missing
- **WHEN** required groups are configured and the token lacks the groups claim
- **THEN** sign-in is refused

#### Scenario: Built-in Google client defaults to deny
- **WHEN** a consumer Google account without a Workspace-domain claim signs in through the built-in client
- **THEN** it is refused

### Requirement: Browser sessions
The system SHALL keep organization browser sessions in server memory under an unguessable id carried in a restricted cookie, and SHALL expire them on idle and absolute timeouts.

#### Scenario: Cookie attributes
- **WHEN** a session cookie is set
- **THEN** it is HttpOnly and SameSite=Lax, and Secure unless single-user mode serves plain http

#### Scenario: Idle expiry
- **WHEN** a session is unused for longer than the idle timeout of 30 minutes (renewed by each use)
- **THEN** it is removed and the next request is unauthenticated

#### Scenario: Absolute expiry
- **WHEN** a session is older than 24 hours
- **THEN** it is removed even if recently used

#### Scenario: Unknown session id
- **WHEN** a request carries an unknown or expired session id
- **THEN** it reads as not signed in

#### Scenario: Revocation
- **WHEN** a person's sessions are revoked
- **THEN** all sessions of that person are removed

### Requirement: State-changing browser requests are protected
The system SHALL require a matching double-submit token and an acceptable Origin header on every state-changing browser request.

#### Scenario: Protected request
- **WHEN** a state-changing request lacks a matching double-submit token or an acceptable Origin header
- **THEN** it is refused

### Requirement: Organization rules and personal rules
The system SHALL load organization auto-accept rules from the administrator configuration and apply them to every person beside that person's own rules.

#### Scenario: Reload notification
- **WHEN** the organization rules are reloaded
- **THEN** listeners are notified

#### Scenario: Rows dropped with warning
- **WHEN** a row does not parse, is a custom rule, uses a scoped-token-only predicate, or exceeds the maximum number of rules
- **THEN** it is dropped with a warning

#### Scenario: Check order for unscoped calls
- **WHEN** an unscoped call is evaluated
- **THEN** the person's own rules are checked first, then the organization's, then the temporary-accept window, and the matching list is recorded as `person` or `organization`

#### Scenario: Scoped token uses only its own rules
- **WHEN** a call is made with a scoped token
- **THEN** only that token's rules are used, never the person's or the organization's

#### Scenario: Invalid rows dropped
- **WHEN** the configuration holds a custom row, a token-only row and a row that does not parse
- **THEN** none of them is loaded

#### Scenario: Both lists match
- **WHEN** a person's rule and an organization rule both match a call
- **THEN** the call is auto-accepted and attributed to the person's rule

#### Scenario: Token ignores organization rules
- **WHEN** a scoped token's call matches only an organization rule
- **THEN** it is not auto-accepted by it

### Requirement: Single-user sign-in
The system SHALL, on a single-user server (organization mode with no identity provider), sign its one administrator in first with a setup code printed only to the server log, then with a WebAuthn passkey enrolled on the security page.

#### Scenario: Setup code lifecycle
- **WHEN** a setup code is issued
- **THEN** it is single-use, in memory only, and normalised from lower case or a missing dash

#### Scenario: Setup code retirement and replacement
- **WHEN** five wrong attempts are made or any passkey exists
- **THEN** the code is retired, and it is replaced only by a restart with no passkey

#### Scenario: Form post binding
- **WHEN** a sign-in form post is made
- **THEN** it is bound to the browser that loaded it by a matching strict cookie and form value and an acceptable Origin

#### Scenario: Fresh session id
- **WHEN** a sign-in succeeds
- **THEN** a fresh session id is minted

#### Scenario: Audited refusals
- **WHEN** a sign-in is refused
- **THEN** the refusal is audited without recording what was typed

#### Scenario: Wrong code budget
- **WHEN** five wrong setup codes are submitted
- **THEN** the setup code stops working and the page says to restart PrivacyFence

#### Scenario: Code after passkey
- **WHEN** a passkey is already enrolled and a correct setup code is submitted
- **THEN** it is refused with the message that a passkey is already set up

#### Scenario: Unbound post
- **WHEN** a sign-in form post lacks the matching binding cookie
- **THEN** it is refused with status 403 and an audit entry

### Requirement: OAuth authorization server for MCP clients
The system SHALL act as an OAuth 2.1 authorization server for MCP clients, with dynamic client registration persisted across restarts.

#### Scenario: Authorization codes
- **WHEN** an authorization code is issued
- **THEN** it is valid 5 minutes, single use, and bound to the signed-in principal and to PKCE

#### Scenario: Access token lifetime
- **WHEN** an access token is issued
- **THEN** it is valid one hour

#### Scenario: Refresh chain lifetime
- **WHEN** refresh tokens are issued
- **THEN** each refresh invalidates the old pair and a chain ends 30 days after its first issue

#### Scenario: Restart behaviour
- **WHEN** the server restarts
- **THEN** refresh tokens survive and access tokens do not

#### Scenario: Revocation cascade
- **WHEN** an access token or its refresh token is revoked
- **THEN** the revocation cascades to the other

#### Scenario: Revoke everything for a person
- **WHEN** everything is revoked for a person
- **THEN** their refresh chains and scoped tokens are removed

#### Scenario: JWT-bearer grant refused
- **WHEN** a client uses the JWT-bearer identity-assertion grant
- **THEN** it is refused

#### Scenario: Registration and authorization limits
- **WHEN** clients register or authorizations start
- **THEN** registered clients are capped at 2000, registration metadata at 8 KiB and in-flight authorizations at 1000

#### Scenario: Stale client pruning
- **WHEN** another client registers
- **THEN** clients unused for 180 days are pruned

#### Scenario: No identity provider
- **WHEN** no identity provider is set up and the server is not single-user
- **THEN** authorization is refused

#### Scenario: Handoff to identity provider
- **WHEN** authorization sends the browser to the identity provider
- **THEN** it uses PrivacyFence's own single-use state, nonce and PKCE pair, and the original client's state travels back untouched

#### Scenario: Code is single use
- **WHEN** an authorization code is exchanged twice
- **THEN** the second exchange fails with invalid_grant

#### Scenario: Refresh rotation
- **WHEN** a refresh token is used
- **THEN** new tokens for the same principal are issued and the old access and refresh tokens no longer work

#### Scenario: Client cap
- **WHEN** a new client registers while 2000 clients are stored and none is stale
- **THEN** registration is rejected as invalid client metadata

#### Scenario: Foreign state refused
- **WHEN** an identity-provider callback carries an unknown, replayed or expired state
- **THEN** it is refused

### Requirement: Consent page for new clients
The system SHALL, after the person is identified and before issuing a code, show a consent page for any MCP client and redirect address the person has not allowed before.

#### Scenario: Consent page content
- **WHEN** the consent page is shown
- **THEN** it names the client (a missing name is shown as an unnamed AI client, with control characters removed and all text HTML-escaped), the host they will return to and the person

#### Scenario: Allow
- **WHEN** the form is posted with a valid CSRF token and the answer is allow
- **THEN** the code is issued and the allowed pair is remembered per person and per redirect address

#### Scenario: Deny
- **WHEN** the person denies
- **THEN** an access_denied error is returned to the client

#### Scenario: Pending consent lifetime
- **WHEN** a pending consent exists
- **THEN** it is single-use and expires after 5 minutes

#### Scenario: Missing consent record
- **WHEN** a consent record is missing or unreadable
- **THEN** it counts as no consent

#### Scenario: First use stops at consent
- **WHEN** a person returns from the identity provider for a client not yet allowed
- **THEN** no code is issued and the browser is sent to the consent page

#### Scenario: Consent is per redirect address and per person
- **WHEN** a client was allowed at one redirect address
- **THEN** a different redirect address, or another person, sees the consent page again

#### Scenario: Wrong CSRF
- **WHEN** the consent form is posted with a wrong CSRF value
- **THEN** the consent is consumed and refused

### Requirement: Built-in OpenID Connect provider
The system SHALL act as an OpenID Connect provider only for web apps the operator lists in the environment, and SHALL refuse the whole configuration when an entry is invalid.

#### Scenario: App entry format
- **WHEN** an app entry is read
- **THEN** it needs a client id, https or localhost-http redirect addresses with no user name or fragment, a secret of at least 32 characters given inline or by file but not both, and an optional PKCE switch

#### Scenario: Invalid entry
- **WHEN** an entry is invalid
- **THEN** the whole configuration is refused with an error that never quotes a secret

### Requirement: Built-in provider endpoints
The system SHALL serve discovery, key-set, authorize, token and userinfo endpoints under `/oidc`, each enforcing its own checks.

#### Scenario: Discovery and key set
- **WHEN** a client asks for discovery or key-set documents
- **THEN** they are served at `/oidc/.well-known/openid-configuration` and `/oidc/jwks`

#### Scenario: Authorize rejects unknown client directly
- **WHEN** `/oidc/authorize` receives an unknown client or unregistered redirect address
- **THEN** it answers directly and never by redirect

#### Scenario: Authorize request requirements
- **WHEN** `/oidc/authorize` is called
- **THEN** it requires response_type code and the openid scope, and requires PKCE S256 unless turned off for that app (a challenge that is sent is always checked)

#### Scenario: Authorize without session or email
- **WHEN** the person has no session, or the account has no email
- **THEN** a person with no session is sent to sign in and an account with no email is refused

#### Scenario: Token endpoint authentication
- **WHEN** `/oidc/token` authenticates the app
- **THEN** it uses the secret by Basic or form, not both

#### Scenario: Userinfo bearer
- **WHEN** `/oidc/userinfo` is called
- **THEN** it accepts only a live bearer access token

#### Scenario: Unregistered redirect
- **WHEN** an authorize request names a redirect address not registered for the client
- **THEN** the response is a 400 and the browser is not redirected

#### Scenario: Missing PKCE
- **WHEN** an authorize request for an app that requires PKCE has no S256 challenge
- **THEN** the browser is redirected back with an invalid_request error

#### Scenario: Both credentials styles
- **WHEN** a token request sends Basic credentials and a client_secret form field
- **THEN** it fails with invalid_request

### Requirement: Single-use codes, ID tokens and in-memory state
The system SHALL issue provider authorization codes valid for 60 seconds, consumed by any redemption attempt and redeemable only by the client and redirect address they were issued for.

#### Scenario: PKCE verifier matching
- **WHEN** a code issued with a challenge is redeemed
- **THEN** it needs a matching verifier

#### Scenario: Token contents and lifetime
- **WHEN** ID tokens and access tokens are issued
- **THEN** the ID tokens are RS256, both are valid 5 minutes, and the ID token carries subject, email, email-verified, name, the nonce when sent and an access-token hash

#### Scenario: Userinfo claims
- **WHEN** userinfo is called with a live access token
- **THEN** it returns those claims until expiry

#### Scenario: In-memory caps
- **WHEN** codes and tokens are stored
- **THEN** they are kept only in memory, capped at 10,000 each, a full code store refuses new codes and the oldest token is dropped

### Requirement: Provider signing key is persistent and protected
The system SHALL keep the provider signing key in a private key file created on first start and reused, and SHALL refuse startup rather than overwrite an existing file that is not a usable RSA key of at least 2048 bits.

#### Scenario: Key created and reused
- **WHEN** the server starts and no key file exists
- **THEN** a private key file is created on first start and reused afterward

#### Scenario: Unusable existing key
- **WHEN** an existing file is not a usable RSA key of at least 2048 bits
- **THEN** startup is refused and the file is never overwritten

#### Scenario: Code redeemed twice
- **WHEN** the same code is redeemed twice
- **THEN** the second redemption fails with invalid_grant

#### Scenario: Downgrade refused
- **WHEN** a code issued without a challenge is redeemed with a code verifier
- **THEN** redemption fails

#### Scenario: Damaged key file
- **WHEN** the signing key file exists but is not a usable RSA key
- **THEN** startup is refused and the file is left unchanged
