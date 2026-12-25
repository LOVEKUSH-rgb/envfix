# EnvFix skill sharing and marketplace v1

## Sharing levels

- **Unshared:** a skill remains in its source workspace library and is not discoverable through marketplace listings.
- **Workspace:** the exact immutable version is listed only to members of its source workspace.
- **Public:** the exact immutable version is listed in the public EnvFix marketplace.

Publishing and withdrawing are owner/admin operations. Publishing requires an active package, no high-risk import flags, a readable SKILL.md, and an explicit publisher attestation that they have the right to share it with the selected audience; the attestation is recorded in the lifecycle audit. Publication does not change the package, grant capabilities, or make it execute.

## Discovery and installation

- Public discovery exposes listing metadata only. A separate detail endpoint returns a bounded SKILL.md preview as inert text.
- Workspace discovery combines public listings with listings shared to that workspace; it does not reveal other workspaces' private listings.
- Installation copies the exact package version and digest into the target workspace. The copy starts disabled and pending review.
- Capability approvals and reviewer identity are never copied. The target workspace must perform its own review and grant process.
- Duplicate slug/version installs are rejected rather than silently replacing existing content.
- Withdrawing a listing removes it from discovery and blocks new installs. Existing installed copies remain in their workspaces and are not remotely changed.

## Trust and provenance

- Imported skill content is untrusted data. Previewing and publishing do not execute scripts or instructions.
- Public listing metadata includes the immutable package digest so consumers can compare provenance.
- Installation preserves the package digest and source URL while recording publication/source package identifiers in the target workspace audit event.
- The marketplace does not certify correctness, safety, ownership, licensing, or publisher identity. Public moderation, abuse reporting, publisher verification, ratings, and licensing enforcement remain future work.
- Workspace sharing is not personal-private access control: workspace members already share the workspace skill library. A personal-only skill visibility mode requires a separate ownership/authorization design.


## API surface

- GET /api/skills/marketplace lists public metadata; GET /api/skills/marketplace/{publication_id} returns a bounded public preview.
- GET /api/workspaces/{workspace_id}/skills/marketplace lists public plus same-workspace listings for an authenticated member.
- GET /api/workspaces/{workspace_id}/skills/marketplace/{publication_id} previews a listing visible to that workspace.
- POST /api/workspaces/{workspace_id}/skills/{skill_id}/publish accepts visibility (workspace or public) and requires acknowledge_rights: true.
- DELETE /api/workspaces/{workspace_id}/skills/{skill_id}/publish withdraws a listing.
- POST /api/workspaces/{workspace_id}/skills/install/marketplace/{publication_id} installs an exact published version into the selected workspace.

The rights-to-share attestation is written to the source workspace's skill lifecycle audit metadata. Workspace and public discovery never return package file bodies; preview endpoints return only bounded SKILL.md text.
