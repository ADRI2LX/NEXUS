# NEXUS peer pairing (manual verification)

1. Provision a private CA, a server certificate with a matching hostname/SAN, and an authorized client certificate using the existing TLS instructions. Protect private keys.
2. On the sending device, serve a selected signed history with serve-selection-tls and run announce-peer with its TLS port, dedicated signing identity and actual server certificate.
3. On the receiving device, run discover-peers against the LAN broadcast or a known private IPv4 address. A fresh signed challenge authenticates the announced signing key but does not establish trust or prove the certificate is held by the responder.
4. Compare both full fingerprints with the sender using an independent trusted channel. Check the expected TLS hostname separately. Do not accept an unfamiliar fingerprint automatically.
5. Run:
```sh
nexus pull-paired-tls CACHE LIB IP:PORT SERVER_NAME CA CERT KEY 3 CERT_FINGERPRINT
```
Replace the placeholders with real local paths, endpoint and the independently confirmed 64-character lowercase certificate fingerprint. The client completes ordinary mutual TLS authentication and checks the leaf certificate fingerprint before requesting any library inventory. A mismatch is terminal, including after reconnection. Certificate renewal changes the pin and requires a new explicit comparison.

This is manual pin-based pairing for a single transfer, not persistent device enrollment, automatic CA provisioning or revocation. Discovery replies are public to the LAN and may expose a stable pseudonymous key fingerprint. Keep announcing opt-in. Mobile native and physical LAN tests remain pending.

## Persistent managed peers (0.72–0.73)
Use certificate-fingerprint TLS_CERT to obtain the BLAKE3 leaf pin. After independently comparing both identity and certificate fingerprints, register the peer with peer-approve DB ID CERT_FINGERPRINT LABEL HOSTNAME. The outbound pull-known-peer command uses stored hostname and pin. An optional incoming registry may be maintained separately; serve-known-peers DB LIB IP:PORT CA CERT KEY REVISION... checks each authenticated client's certificate against that registry before any library inventory is returned. Changes take effect for new connections, including after a server restart. A revoked outgoing record blocks new managed invocations, not ongoing ones. Revocation is local, not CA-wide; legacy commands remain available and do not consult these registries. Keep DBs outside shared stores, in trusted private directories. The certificate pin is the actual enforcement credential; the identity label is manually associated. There is no automatic key rotation, certificate issuance or mobile integration.
