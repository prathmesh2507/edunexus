# Super Admin guide

## First owner

Bootstrap the first Super Manager from the control-plane container. The
command is intentionally disabled after any platform account exists. Use a
unique password, enroll the displayed TOTP URI in an authenticator, and store
one-time recovery codes in an approved password manager.

## Roles

The platform provides operations, licensing, support, and release roles.
Super Managers can edit permissions for non-owner roles in the Platform Users
view. Only assign the minimum capabilities needed; the immutable owner role
cannot be edited. User activation and deactivation are available in the
directory.

## Institution operations

Register institution metadata, select a subscription plan, issue a signed
license, register deployment metadata, and activate once the required
onboarding conditions are met. Do not enter institution database URLs,
credentials, student/staff records, or backups. Send the one-time deployment
credential to the institution through a secure channel.

## Support and releases

Support tickets are platform-side records; the current release has no
institution-facing portal, so do not mark a message delivered externally.
Release artifacts are signed and stored on the platform artifact volume.
Publish only reviewed artifacts and preserve the signing key separately.

## Updates

Select an update policy per deployment and prepare a job for a published
release. Manual jobs remain pending until the institution-side agent
authenticates and approves. Scheduled jobs become available at the configured
time. The control plane does not run installation commands or migrations.
Consult [the update system](UPDATE_SYSTEM.md) for the agent contract and
limitations.
