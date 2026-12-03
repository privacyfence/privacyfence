## Why

Issue https://github.com/privacyfence/privacyfence/issues/1215: a routine that holds a scoped token can download a Drive file when personal data is found, if the token's personal-data boxes allow it. The same routine cannot download a Confluence attachment: `confluence_download_attachment` is in no personal-data set, so a flagged attachment is denied even when a token rule covers it.

## What Changes

- A scoped token's two personal-data boxes cover `confluence_download_attachment` the way they cover `drive_download_file`: the reads box when the attachment comes back inside the result, the exports and downloads box when it is delivered as a link.
- A Confluence download is delivered the way the approval was told (inline or link), and a token with only the reads box is refused rather than given a link.

## Capabilities

### Modified Capabilities
- `tool-gating`: the scoped-token requirement gains the Confluence attachment cases.

## Impact

`privacyfence_check_policy` reports `allowed_unless_inline` for the Confluence tool as well. The Settings help, the denial text and the sync preflight note name Confluence attachment downloads.
