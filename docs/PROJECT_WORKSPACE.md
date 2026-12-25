# Project workspace

The project workspace stores bounded text files in the database. File contents are inert data; the feature never executes scripts or writes to the host filesystem.

## API and security contract

- Every route requires authentication and workspace membership; every project lookup is scoped to the requested workspace.
- File paths are relative and validated. Traversal, credential files, environment files and control characters are rejected.
- A file is limited to 128 KiB. A staged request is limited to 20 files and 512 KiB total.
- Search scans at most 500 files / 2 MiB and returns at most 20 bounded snippets.
- Staging a change does not modify the current project snapshot. It records expected file versions and rejects stale versions.
- Only workspace owners/admins may approve or reject. A requester cannot approve or reject their own proposal.
- Approval rechecks expected versions before applying changes and records immutable revisions plus audit events.
- Rollback creates a new staged proposal from a prior revision; it never rewrites history and still requires independent approval.
- Agents may stage project changes only for their selected project and with explicit workspace grants.

## React workspace

The React Projects page uses the existing project API for project creation, file listing/reading, bounded content search, revision history, staged change requests, review diffs, approval/rejection and rollback proposals. It does not introduce a second storage or permission system. Project file contents and diffs render as text only.
