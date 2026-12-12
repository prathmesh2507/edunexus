# Render Staging Acceptance Checklist

## Infrastructure

- [ ] Institutional web service created
- [ ] Super Admin web service created
- [ ] Institutional PostgreSQL created with private connection
- [ ] Platform PostgreSQL created with private connection
- [ ] Institutional Redis-compatible Key Value created
- [ ] Platform Redis-compatible Key Value created
- [ ] Separate secrets and signing keys configured
- [ ] HTTPS application URLs recorded
- [ ] Trusted hosts configured
- [ ] Persistent disks or S3 configured

## Institutional acceptance

- [ ] Manager login and MFA
- [ ] Admin login
- [ ] Teacher login
- [ ] Student login
- [ ] Librarian login
- [ ] Account creation
- [ ] Student import
- [ ] Attendance
- [ ] Examinations
- [ ] Published results
- [ ] Fee assignment and payment
- [ ] Library issue/return
- [ ] Student requests
- [ ] File upload/download
- [ ] Logout/session revocation

## Super Admin acceptance

- [ ] Super Manager login/MFA
- [ ] Operations Manager access
- [ ] License Manager access
- [ ] Support Manager access
- [ ] Release Manager access
- [ ] Institution creation
- [ ] Manager invitation
- [ ] License workflow
- [ ] Platform backup verification
- [ ] Audit logging

## Isolation

- [ ] Cross-institution API denied
- [ ] Institution database differs from platform database
- [ ] Institution Redis differs from platform Redis
- [ ] Institution remains healthy when control plane is stopped
- [ ] Platform cannot access institutional academic tables
