# Final Deployment Readiness Checklist

## Repository

- [ ] Local real secrets rotated as required
- [ ] `.env` files remain untracked
- [ ] Generated caches removed
- [ ] Tracked logs removed
- [ ] Docker ignore rules verified
- [ ] Migration heads unchanged
- [ ] Docker builds verified
- [ ] Offline tests passed
- [ ] Live PostgreSQL tests passed
- [ ] Playwright tests passed
- [ ] Docker builds passed

## Render resources

- [ ] Institutional web service
- [ ] Super Admin web service
- [ ] Institutional PostgreSQL
- [ ] Platform PostgreSQL
- [ ] Institutional Redis/Key Value
- [ ] Platform Redis/Key Value
- [ ] Separate secrets
- [ ] Separate Ed25519 key pairs
- [ ] Separate MFA/backup Fernet keys

## Deployment

- [ ] HTTPS URLs configured
- [ ] Trusted hosts configured
- [ ] SMTP configured
- [ ] S3 storage configured if required
- [ ] Health checks configured
- [ ] Pre-deploy migrations verified
- [ ] Backup and restore tested
- [ ] Browser staging acceptance executed

## Final classification

**CLEANUP COMPLETE — VALIDATION PASSED**

No staging deployment occurred. Repository cleanup, regression checks and Docker validation passed, but Render staging provisioning remains an external manual action.
