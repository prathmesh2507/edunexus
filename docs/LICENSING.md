# Offline Licensing

Licenses are signed JSON documents. The public key is safe to distribute; the
Ed25519 private key must remain only on the platform owner's secure machine.

Generate an Ed25519 keypair with OpenSSL:

```powershell
openssl genpkey -algorithm Ed25519 -out edunexus-license-private.pem
openssl pkey -in edunexus-license-private.pem -pubout -out edunexus-license-public.pem
```

Issue a license:

```powershell
py backend\utils\license_issuer.py --private-key C:\secure\edunexus-license-private.pem --institution-id <uuid> --institution-name "College Name" --plan standard --expires-at 2027-12-31 --student-limit 1000 --modules core,library,reporting --output <license.json>
```

Set `LICENSE_FILE` and `LICENSE_PUBLIC_KEY` to the delivered file and public key
contents. Expired licenses enter a configurable 7-day grace period and never
delete or encrypt records.
