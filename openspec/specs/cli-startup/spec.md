# cli-startup Specification

## Purpose
The `privacyfence-app` command starts the PrivacyFence server and also offers one-shot administrator options that act on the server's data directory and exit. This capability covers those options, the single-instance guard, the refusal of unreadable or unprepared configuration and data, and how the mode setting is validated at start.

## Requirements

### Requirement: Data directory is checked before any option runs
The system SHALL check the data directory before it runs any command-line option or reads `settings.yaml`, refusing to start with a "Configuration error" message and exit code 1 when the directory was last used by a newer data format, holds desktop-install data outside an organization server, or holds person data without a data-format marker at the current format.

#### Scenario: Data from a newer release
- **WHEN** `data_format.json` in the data directory has a `format` greater than the one this release writes and `privacyfence-app` is started
- **THEN** it prints a Configuration error naming the release that last used the data and exits with code 1 without reading `settings.yaml`

#### Scenario: Desktop data directory
- **WHEN** the data directory contains a `web_base_url` or `mcp_token` file (at its root or under `authority/`) and no `org/org_bundle.json` or `org/org_config.json` with `"mode": "org"`
- **THEN** startup is refused with a message that the directory belongs to a desktop install

### Requirement: Data-format marker is written for a fresh data directory
The system SHALL write `data_format.json` (with `format`, `written_by` and `completed_at`) into a data directory that holds no person data, and SHALL refuse a directory that holds person data (`users`, `org`, `credentials` or `authority` content) but no marker at format 7 or later, telling the operator to run the latest PrivacyFence 7 first.

#### Scenario: Empty directory
- **WHEN** the data directory is empty, or its `org/` holds only `admin_config.json`, or its data directories are empty
- **THEN** startup writes the marker and continues

#### Scenario: Person data without a marker
- **WHEN** `credentials/` contains a file and there is no marker
- **THEN** startup is refused with the "has not been prepared for PrivacyFence 8" message and no marker is written

#### Scenario: Marker cannot be written
- **WHEN** the data directory is fresh but not writable
- **THEN** startup is refused with a message that the marker could not be written and that the directory must be writable

### Requirement: Marker is earned by a successful per-person upgrade pass
The system SHALL, at every server start, check every person's data and write the marker only when no problems are found, and SHALL log each problem prefixed "Not ready for PrivacyFence 8: " without stopping the start.

#### Scenario: Everything upgraded
- **WHEN** the admin config exists and every person's `settings.yaml` and `scoped_tokens.json` are in the current format and the marker is missing or below format 7
- **THEN** the marker is written and the readiness status is ready

#### Scenario: Problem with one person
- **WHEN** one person's `settings.yaml` is not a mapping, or a scoped token entry still names only rules
- **THEN** a "Not ready" problem is logged for that person, the other people's data is still processed, and no marker is written

#### Scenario: No admin config
- **WHEN** the admin config has not been created
- **THEN** the problem "the admin config has not been created" is reported and no marker is written

### Requirement: Legacy v1 policy sections in settings.yaml are refused
The system SHALL refuse to start with a "Configuration error" and exit code 1 when `settings.yaml` still contains the v1 auto-accept policy sections, naming each section found and telling the operator to recreate the rules on the Settings auto-accept page, and SHALL NOT convert them automatically.

#### Scenario: v1 section present
- **WHEN** `settings.yaml` contains `auto_accept_rules` or `auto_accept_grants` that were not left behind by an earlier automatic conversion
- **THEN** startup prints the error naming the section(s) and exits with code 1

#### Scenario: Leftover of an earlier conversion
- **WHEN** such sections remain next to an `auto_accept:` section that an earlier release already converted
- **THEN** startup removes them from the file, logs that it did so, and starts normally

### Requirement: Settings file is created and validated at start
The system SHALL read `settings.yaml` from the path given by `--config` (default: `config/settings.yaml` under the authority directory), create it from the packaged example when it does not exist, and refuse to start with a Configuration error when it does not parse to a mapping.

#### Scenario: First run
- **WHEN** `privacyfence-app` starts and the settings file does not exist
- **THEN** a default `settings.yaml` in the current policy format is created and loaded

#### Scenario: Not a mapping
- **WHEN** the settings file parses to a list
- **THEN** startup is refused with a Configuration error and exit code 1

### Requirement: Only one server instance runs
The system SHALL hold an exclusive lock on `privacyfence.lock` in the data directory while it runs, and a second instance that cannot take the lock SHALL print "PrivacyFence daemon is already running." to standard error, log it at info level and exit with code 0 without building connectors.

#### Scenario: Second start
- **WHEN** another instance already holds the lock
- **THEN** the new process exits 0, logs no error-level record, and prints the already-running message to stderr

### Requirement: Mode must be organization mode
The system SHALL accept an unset `PRIVACYFENCE_MODE` (an empty value counts as unset) or the value `org`, and SHALL refuse to start for `local` (with a message that desktop mode is not part of PrivacyFence 8) and for any other value (with a message that it must be "org"); the same check applies to a `mode` key in a legacy bundle.

#### Scenario: Local mode
- **WHEN** `PRIVACYFENCE_MODE=local`
- **THEN** startup is refused with a message that desktop mode is not part of PrivacyFence 8

#### Scenario: Other value
- **WHEN** `PRIVACYFENCE_MODE` is set to a value other than `org` or `local`
- **THEN** startup is refused with a message that the variable must be "org"

### Requirement: Revoking one person's scoped tokens
The system SHALL, for `--revoke-scoped-tokens PRINCIPAL_ID`, revoke every scoped token of the named account, print "Revoked N scoped token(s) for PRINCIPAL_ID." and a note that a running server deletes the tokens' n8n credentials within 5 minutes, and exit 0 without starting the server; it SHALL print "No such account." to standard error and exit 1 when the id is neither `local` nor an existing user directory.

#### Scenario: Known account
- **WHEN** `--revoke-scoped-tokens alice` is given and `users/alice` exists with two tokens
- **THEN** the output starts with "Revoked 2 scoped token(s) for alice." and the exit code is 0

#### Scenario: Unknown account
- **WHEN** the id names no existing account
- **THEN** "No such account." is printed to stderr and the exit code is 1

### Requirement: Releasing a person's Peek or Grist connection
The system SHALL, for `--peek-release PRINCIPAL_ID` and `--grist-release PRINCIPAL_ID`, refuse with "No such account." and exit 1 for an unknown account or for `local`, refuse with exit 1 when the automatic provisioning for that service is not enabled or its provisioning key is not set in the environment, and otherwise forget the stored connection locally, ask the service to release it, print a "Released the Peek connection of ..." or "Released the Grist connection of ..." message and exit 0.

#### Scenario: Peek release
- **WHEN** `--peek-release alice` runs with provisioning enabled and the key set
- **THEN** the output starts with "Released the Peek connection of alice. The Peek account stays." and says whether a token was revoked

#### Scenario: Grist key created by the provisioner
- **WHEN** `--grist-release alice` runs and the provisioner revoked the key
- **THEN** the output says the Grist API key PrivacyFence was given is deleted in Grist

#### Scenario: Grist provisioner call fails
- **WHEN** the provisioner request fails
- **THEN** stderr says PrivacyFence has already forgotten the key and to run `--grist-release` again, and the exit code is 1

#### Scenario: Provisioning not enabled
- **WHEN** the organization config does not enable automatic provisioning for the service
- **THEN** stderr says it is not enabled and the exit code is 1

### Requirement: Printing relay DNS records
The system SHALL, for `--relay-dns-records`, print one line per sign-in domain the relay has not found proven in DNS, print a confirmation that every domain is proven when there are none, print that no records are needed when the server does not use the built-in Google sign-in, and exit 0 without starting the server.

#### Scenario: All domains proven
- **WHEN** `--relay-dns-records` runs and no domain is missing
- **THEN** the output contains "every sign-in domain is proven in DNS"

### Requirement: Printing environment lines from a legacy bundle
The system SHALL, for `--print-env-from-bundle`, print `PRIVACYFENCE_*` lines for the mode, server and identity-provider settings of the legacy organization bundle, never print the identity provider's client secret, and exit 1 with a message when there is no bundle or the bundle is not an organization bundle.

#### Scenario: Secret goes to a file
- **WHEN** `--print-env-from-bundle --idp-secret-file PATH` is run and PATH does not exist
- **THEN** the secret is written to a new file at PATH with mode 0600 and the printed lines name that file through the `PRIVACYFENCE_IDP_CLIENT_SECRET_FILE` variable instead of containing the secret

#### Scenario: Existing secret file
- **WHEN** PATH already exists
- **THEN** it is not overwritten, a message says so on stderr and the exit code is 1

#### Scenario: Secret file option alone
- **WHEN** `--idp-secret-file` is given without `--print-env-from-bundle`
- **THEN** the command exits with a usage error "--idp-secret-file goes with --print-env-from-bundle"

### Requirement: Retiring the legacy bundle
The system SHALL, for `--retire-bundle`, import the bundle's app credentials as connector configs, mark the adopted record as retired, delete `org/org_bundle.json`, print that the bundle is retired and exit 0 only when the environment's server address, identity-provider issuer and client id equal the bundle's; otherwise it SHALL print "Not retiring org_bundle.json: ..." naming the differing variable, change nothing and exit 1.

#### Scenario: Environment matches
- **WHEN** the three environment values equal the bundle's and the bundle is the adopted one
- **THEN** the bundle file is deleted, the adopted record says retired and no secret appears in the output

#### Scenario: Environment differs
- **WHEN** `PRIVACYFENCE_ISSUER_URL` differs from the bundle's server address
- **THEN** the command exits 1 naming `PRIVACYFENCE_ISSUER_URL` and the bundle file and connector configs are untouched
