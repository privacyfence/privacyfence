# sync-recipes Specification

## Purpose
Describes the separate privacyfence-sync package, a command line client that runs a YAML recipe of tool, script, template and trigger steps against a PrivacyFence server on a schedule with no AI model involved. It is an ordinary client of the server's MCP endpoint, holds no service credentials, declares its runs unattended by default and never imports the server's own code.

## Requirements

### Requirement: Recipe file format
The system SHALL accept a recipe only as a YAML mapping with version 1, a name of 1 to 63 lowercase letters, digits and dashes, an optional server and work_dir (default "work"), and 1 to 50 steps, and SHALL refuse any other top-level key.

#### Scenario: Valid recipe
- **WHEN** privacyfence-sync check is run on a valid recipe
- **THEN** it prints the recipe name and step count followed by OK and exits 0, with no network call

#### Scenario: Invalid recipe
- **WHEN** the file is not YAML, is not a mapping, has version other than 1, a bad name, an unknown key or zero or more than 50 steps
- **THEN** the command exits 1 with a message that starts with the recipe path

### Requirement: Step identity and kinds
The system SHALL require each step to have a unique id of 1 to 40 lowercase letters, digits, dashes or underscores and exactly one of tool, run, template or trigger, and SHALL refuse keys not valid for that kind.

#### Scenario: Two kinds in one step
- **WHEN** a step has both tool and run
- **THEN** the recipe is refused with "needs exactly one of tool, run, template, trigger"

#### Scenario: Duplicate id
- **WHEN** two steps share an id
- **THEN** the recipe is refused naming the duplicate

### Requirement: Tool steps for exports, downloads and uploads
The system SHALL treat grist_export_records, grist_export_sql, salesforce_export_report, jira_export_issues and assets_export_objects as exports that need args.file_name ending in .csv or .json, drive_download_file as a download that needs save_as, and grist_import_csv, grist_update_csv and peek_upload_page as uploads that need file and must not be given local_path, upload_id or html.

#### Scenario: Export needs a plain file name
- **WHEN** an export step has file_name containing a slash, a leading dot, or another extension
- **THEN** the recipe is refused

#### Scenario: Upload without file
- **WHEN** an upload tool step has no file
- **THEN** the recipe is refused with "needs file"

#### Scenario: file or skip_if_empty on another tool
- **WHEN** a tool step that is not an upload tool sets file or skip_if_empty
- **THEN** the recipe is refused

### Requirement: Script steps
The system SHALL run a run step's Python script, located inside the recipe's folder, with the work folder as its working directory and without any environment variable beginning with PRIVACYFENCE_, SHALL fail the step when the script exits non-zero, runs past timeout_seconds (default 600, 1 to 3600) or does not write a declared output, and SHALL treat exit code 10 as stopping the run successfully.

#### Scenario: Script stops the run
- **WHEN** a script exits with code 10
- **THEN** the run ends with exit code 0, later steps do not run and the output says "nothing to do, run stopped"

#### Scenario: Script fails
- **WHEN** a script exits with another non-zero code
- **THEN** the run fails with exit code 2 and the message includes the end of the script's error output

#### Scenario: Token hidden from scripts
- **WHEN** a script runs
- **THEN** it does not see any variable starting with PRIVACYFENCE_

### Requirement: File and value references
The system SHALL let a later step refer to files produced by an earlier step, and to values inside a JSON file written as ${ref:path} with dotted keys and numeric list indexes, and SHALL refuse at load time a reference to a step that does not come earlier or to a file that is not JSON.

#### Scenario: Whole-value reference keeps its type
- **WHEN** an argument string is exactly one ${ref:path} reference
- **THEN** the argument becomes the looked-up value with its JSON type, while a reference inside longer text is inserted as text

#### Scenario: Script placeholders
- **WHEN** a script argument uses {file:ref}, {output:name}, {work_dir} or {recipe_dir}
- **THEN** each is replaced by an absolute path, and an unknown placeholder or an output not declared by that step is refused at load time

#### Scenario: Missing value at run time
- **WHEN** a path does not exist in the JSON file
- **THEN** the run fails with exit code 1 naming the step

### Requirement: Dashboard template step
The system SHALL render a template step by placing the JSON data file's content, with angle brackets, ampersand and line separators escaped, at the single marker /*PRIVACYFENCE_SYNC_DATA*/null in the template and writing the result to the step's output file.

#### Scenario: Marker count
- **WHEN** the template does not contain the marker exactly once
- **THEN** the step fails saying the template must contain the marker exactly once

#### Scenario: Script-breaking characters
- **WHEN** the data contains a closing script tag
- **THEN** the written page contains no raw angle bracket from the data

### Requirement: Trigger step
The system SHALL let a trigger step start a Claude Code scheduled task by its ID (starting trig_) using an API token read from an environment variable whose name starts with PRIVACYFENCE_ (never PRIVACYFENCE_TOKEN or PRIVACYFENCE_MCP_URL), optionally passing text of at most 65,536 characters.

#### Scenario: Token variable empty
- **WHEN** a run starts and a trigger step's variable is empty
- **THEN** the run fails with exit code 4 before any step runs

#### Scenario: Refusals from the service
- **WHEN** the scheduled-task service answers 401 or 403, or 429
- **THEN** the run fails with exit code 4 for 401 or 403, and exit code 2 stating the next scheduled run tries again for 429

### Requirement: Running a recipe against the server
The system SHALL run steps in order through the server's MCP endpoint, passing each tool call a reason naming the recipe and step unless the step sets one, and SHALL resolve the server from --server, then the recipe's server, then PRIVACYFENCE_MCP_URL, then a local default address.

#### Scenario: Unattended by default
- **WHEN** privacyfence-sync run is used without --attended
- **THEN** it calls privacyfence_begin_unattended_session before the first step and privacyfence_end_unattended_session after the last, and a server that refuses stops the run with a message naming the Admin Features page and --attended

#### Scenario: Attended run waits for approval
- **WHEN** run is used with --attended and a call returns approval_pending
- **THEN** it prints the approval address and waits for the decision for up to 16 minutes, failing with exit code 3 if denied or undecided

#### Scenario: Result file
- **WHEN** run is given --result-file
- **THEN** a JSON file is written with version, recipe, outcome (ok, no_change, recipe_error, failed, denied or not_signed_in), exit_code, stopped_at_step, start and finish times

### Requirement: File transfer in a run
The system SHALL upload a file for an upload step through privacyfence_create_upload_slot and a PUT to the returned address, SHALL receive export and download results by link, inline content or local disk delivery, checking the reported SHA-256, and SHALL refuse a link that is not an agent-fetchable one.

#### Scenario: Empty source skipped
- **WHEN** an upload step has skip_if_empty and its source CSV has no data rows or its JSON is an empty list
- **THEN** the step is skipped and its saved result is {"skipped": true}

#### Scenario: Checksum mismatch
- **WHEN** the downloaded bytes do not match the SHA-256 the tool reported
- **THEN** the step fails

#### Scenario: Browser-only link
- **WHEN** the server hands out a download link that is not the capability fetch link
- **THEN** the run fails telling the administrator to turn agent_links on

### Requirement: Sign-in and credentials
The system SHALL authenticate with the token in PRIVACYFENCE_TOKEN (or the variable named by --token-env), removing it from its own environment, and otherwise with the stored OAuth sign-in created by privacyfence-sync login --server, and SHALL never accept a token as a command line argument.

#### Scenario: Not signed in
- **WHEN** no token variable is set and no stored sign-in exists for the server
- **THEN** the command exits 4 with a message telling the person to run privacyfence-sync login for that server

#### Scenario: Login
- **WHEN** login succeeds
- **THEN** it prints that it signed in, and the tokens are stored in a file readable only by the owner, one per server

#### Scenario: Login callback
- **WHEN** login runs
- **THEN** it listens on the loopback port 33418 by default (--callback-port changes it) and fails if no sign-in arrives within 5 minutes

### Requirement: Preflight check
The system SHALL, for privacyfence-sync preflight, ask the server with the run's own credentials whether each tool step is available and covered by an auto-accept rule, without running it, report each step as ok, needing approval, not available or unknown, and exit 0 only when no step has a problem and 3 otherwise.

#### Scenario: Uncovered step
- **WHEN** a step is not covered by a rule on an unattended check
- **THEN** its line says it would need approval and an unattended run would be denied, with the first suggested rule when the server sent one

#### Scenario: Tool not offered
- **WHEN** a step's tool is not in the server's tool list
- **THEN** its line says it is not available and the summary counts a problem

#### Scenario: Expired token
- **WHEN** the scoped token has zero days left
- **THEN** preflight prints a problem line saying the token has expired

### Requirement: Permissions listing
The system SHALL, for privacyfence-sync permissions, list for each tool step whether it is covered, needs a rule or depends on run-time content, then the rules the recipe needs and the tools a scoped token needs, and with --json print one JSON object with version 1, recipe, steps, needed and tools.

#### Scenario: JSON output
- **WHEN** permissions is run with --json
- **THEN** one line of JSON is printed holding the recipe name, per-step status, the merged needed rules and the sorted tool names

#### Scenario: Empty scope
- **WHEN** a scoped token sees no tools besides the privacyfence_* meta-tools
- **THEN** the command exits 4 saying the token sees no tools

### Requirement: Exit codes
The system SHALL exit 0 on success or a script-requested stop, 1 for a recipe or reference error, 2 for a step failure, a script failure or an unreachable server, 3 for a denied request, and 4 for a missing or expired sign-in.

#### Scenario: Denied step
- **WHEN** the server denies a step's request
- **THEN** the exit code is 3

#### Scenario: Server unreachable
- **WHEN** the server cannot be reached
- **THEN** the exit code is 2 with a message beginning "cannot reach the server"

### Requirement: No dependency on the server's code
The system SHALL NOT import any module of the privacyfence server package, so it installs and runs on a computer that has no PrivacyFence install.

#### Scenario: Import scan
- **WHEN** every source file of the package is scanned for imports
- **THEN** none imports privacyfence or a submodule of it
