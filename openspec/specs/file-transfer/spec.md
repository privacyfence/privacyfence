# file-transfer Specification

## Purpose
Moves file bytes between an agent and PrivacyFence without ever giving the server access to the agent's filesystem. Uploads arrive through a one-time capability URL created by privacyfence_create_upload_slot, downloads and exports that are too large or too sensitive to return inline leave through a one-time link, and everything held on the server's disk is encrypted and short-lived.

## Requirements

### Requirement: Upload slot creation
The system SHALL let an agent call privacyfence_create_upload_slot with a filename and reason, and SHALL return an upload_id, an upload_url ending in /mcp-files/slots/<upload_id>, the method PUT, max_bytes (50,000,000), an expires_at time and a curl example, without gating or approving anything.

#### Scenario: Slot is created
- **WHEN** an agent calls privacyfence_create_upload_slot with a filename
- **THEN** the result contains upload_id, upload_url, method "PUT", max_bytes 50000000, expires_at and example, and upload_url embeds the upload_id

#### Scenario: Declared size over the cap
- **WHEN** the call passes size_bytes larger than 50,000,000
- **THEN** the call fails with a message naming the upload-slot byte limit and no slot is created

#### Scenario: Trailing slash on the base address
- **WHEN** the server's base address ends with a slash
- **THEN** upload_url contains no doubled slash before /mcp-files/slots

### Requirement: Capability upload by PUT
The system SHALL accept the file bytes through an unauthenticated PUT to /mcp-files/slots/<upload_id>, treating the token in the URL as the only credential, and SHALL answer 204 with Cache-Control no-store on success.

#### Scenario: Upload without any header
- **WHEN** a client PUTs bytes to a live slot URL with no Authorization header
- **THEN** the response is 204 and the bytes are staged for the principal who created the slot

#### Scenario: Unknown, malformed or expired slot
- **WHEN** a client PUTs to a token that is unknown, expired, not valid base64url, or not 32 bytes long
- **THEN** the response is 404 "Not found." with Cache-Control no-store

#### Scenario: Second or oversized upload
- **WHEN** a client PUTs to an already filled slot, or sends more than max_bytes
- **THEN** the response is 409 for the filled slot and 413 for the oversized stream, and an oversized upload leaves the slot unfilled

### Requirement: Uploads are encrypted at rest per principal
The system SHALL store uploaded bytes only as AES-256-GCM ciphertext in the creating principal's own uploads directory, with the key derived from the slot token, and SHALL never write the token or the key to disk.

#### Scenario: Disk content is not plaintext
- **WHEN** a slot has been filled and its file on disk is read
- **THEN** the content does not contain the uploaded plaintext

#### Scenario: Failed write does not burn the slot
- **WHEN** writing the ciphertext fails during a PUT
- **THEN** the slot is treated as unfilled and a retried PUT can still succeed

### Requirement: Uploads are referenced as upload:<id>, never as paths
The system SHALL accept a file in a tool call only as an upload:<upload_id> reference (or inline bytes or an upload_id parameter), and SHALL refuse any other value, including a filesystem path, with a message telling the agent to call privacyfence_create_upload_slot.

#### Scenario: Path given instead of a reference
- **WHEN** a tool that takes a file receives a plain path
- **THEN** the call fails with "This tool takes a file through an upload slot" guidance and no file on the server's disk is read

#### Scenario: Malformed reference
- **WHEN** a tool receives upload: followed by a value that is not a 32-byte base64url token
- **THEN** the call fails with an "invalid upload reference" message

### Requirement: Upload is claimed exactly once, after the gate
The system SHALL read an upload when the tool call starts, keep it available while the call waits for approval, and consume the slot only after the gate has passed, so that a slot backs exactly one approved write.

#### Scenario: Call stops at a pending approval
- **WHEN** a call using an upload is held for approval and the same call is re-issued after the decision
- **THEN** the re-issued call finds the same bytes

#### Scenario: Slot already used
- **WHEN** two calls read the same slot and the first has consumed it after its gate
- **THEN** the second fails with "The uploaded file expired or was already used by another call" before writing anything

#### Scenario: Another principal
- **WHEN** a different principal references the slot
- **THEN** the error is identical to the one for an expired or already used slot

### Requirement: Upload slot lifetime and startup sweep
The system SHALL expire an unclaimed slot 10 minutes after creation, extend a slot that a call has read to outlive that call's pending approval, delete expired ciphertext, and delete every leftover upload ciphertext file of every principal when the server starts.

#### Scenario: Expired slot
- **WHEN** a slot's time has passed without being claimed
- **THEN** a PUT or a tool reference finds nothing, and its ciphertext file is removed

#### Scenario: Restart
- **WHEN** the server starts and uploads directories contain ciphertext files
- **THEN** those files are deleted

### Requirement: Large results and exports are delivered through a one-time link
The system SHALL stage a download too large to return inline, and every export file, as encrypted bytes on the server and return a result with delivery "link", name, size_bytes, download_url, expires_at and a note that nothing was saved to a file.

#### Scenario: Link result
- **WHEN** an export tool completes after approval
- **THEN** the result carries a download_url that expires after the configured link lifetime (300 seconds by default)

#### Scenario: Delivery size limit
- **WHEN** the file is larger than file_bridge max_download_bytes in settings (200,000,000 by default)
- **THEN** the call fails naming the limit and nothing is staged

#### Scenario: Result with a staged link is not replayed
- **WHEN** a call staged a download
- **THEN** an identical later call does not reuse the earlier result

### Requirement: Staged download claim is single-use and indistinguishable on failure
The system SHALL serve a staged download once through GET /mcp-files/fetch/<token> without credentials (default, download_delivery agent_links), or through GET /downloads/<token> for a signed-in matching principal when agent_links is off, and SHALL answer 404 for unknown, expired, wrong-principal or already claimed tokens alike.

#### Scenario: Capability fetch
- **WHEN** a client GETs a live fetch link
- **THEN** the response is 200 with Cache-Control no-store and an X-Content-SHA256 header, and a second GET returns 404

#### Scenario: Browser link without sign-in
- **WHEN** a browser opens /downloads/<token> without a session
- **THEN** it is redirected to /login with next pointing back to the same link

#### Scenario: Browser link as another person
- **WHEN** a different signed-in person opens the link, or the request comes from another origin
- **THEN** the response is 404 for the former and 403 "Cross-origin request rejected." for the latter

#### Scenario: Browser download headers
- **WHEN** the matching person opens the link
- **THEN** the response is an attachment with the file name, Cache-Control no-store and X-Content-Type-Options nosniff

### Requirement: Staged downloads are encrypted, short-lived and audited
The system SHALL keep a staged download encrypted per principal for 300 seconds by default, delete leftover download ciphertext of every principal at startup, and write an audit entry when the file is served that names the releasing request and agent but never contains the token.

#### Scenario: Served row
- **WHEN** a staged download is claimed
- **THEN** the audit log of the principal who staged it gains a served entry carrying the releasing request id and agent

#### Scenario: Audit failure
- **WHEN** writing the audit entry fails
- **THEN** the download still succeeds

#### Scenario: Name is reduced to a base name
- **WHEN** a file is staged with a name containing directories
- **THEN** only the base name is served, and "file" is used if it is empty

### Requirement: Organization controls over exports and staging
The system SHALL hide and refuse the export tools (grist_export_records, grist_export_sql, salesforce_export_report, jira_export_issues, assets_export_objects) when download_delivery allow_exports is false, and SHALL refuse a delivery that needs staging when allow_disk_staging is false.

#### Scenario: Exports off
- **WHEN** allow_exports is false
- **THEN** the export tools are absent from the tool list and a call to one fails saying the organization turned off the export tools

#### Scenario: Staging off
- **WHEN** allow_disk_staging is false and an export would be delivered by link
- **THEN** the call fails naming download_delivery.allow_disk_staging

### Requirement: Export file naming and rendering
The system SHALL accept an export file_name only as a plain name of at most 200 characters ending in .csv or .json, rendering CSV or JSON accordingly.

#### Scenario: Invalid name
- **WHEN** the name contains a slash, backslash or NUL, starts with a dot, or has another extension
- **THEN** the call fails with "file_name must be a plain file name ending in .csv or .json, such as Contacts.csv."

#### Scenario: Spreadsheet-safe cells
- **WHEN** a CSV export is marked spreadsheet-safe and a text cell starts with a formula trigger character
- **THEN** the cell is written with a leading apostrophe
