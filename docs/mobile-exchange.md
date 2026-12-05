# Portable signed text exchange
On desktop, export selected signed text and its ancestors:
```sh
nexus export-text-bundle LIBRARY selection.json REVISION_ID
nexus inspect-text-bundle selection.json
```
Copy the JSON file to the phone using a trusted file transfer method. In Android choose Import signed batch; in iOS choose Importer un texte ou un lot signé. Confirm import. Each signature and content hash is verified. Existing documents are not overwritten. A mobile batch may lack ancestors, reported separately; missing-parent count describes the batch, not the full device library.
Export all mobile signed documents if they fit 1 MiB, or export an individual document. Copy the JSON back to desktop:
```sh
nexus import-text-bundle LIBRARY selection.json
```
Desktop import requires a complete ancestor graph in the batch. Mobile exports do not automatically add absent ancestors. Limits: 128 documents and 1 MiB serialized batch, 512 KiB individual capsule. Only ordinary UTF-8 signed texts. No attachments, encryption or automatic network synchronization. A storage failure can leave a partial set of valid imported documents; re-import is idempotent. Do not share sensitive contents without permission.

## Direct reception over a local network (v0.84)
Use existing private CA provisioning with a dedicated client certificate and server certificate whose SAN matches the hostname. Export a selection with export-text-bundle. On the PC run:
```sh
nexus serve-text-bundle selection.json PRIVATE_IP:7878 ca.pem server.pem server.key CLIENT_PIN
```
Obtain the client pin using certificate-fingerprint client.pem and compare independently. A receiver profile is a private JSON file with exactly these fields: endpoint (private IPv4:port), hostname (TLS certificate name), ca_pem, client_cert_pem, client_key_pem (complete PEM strings including line breaks). Never commit or distribute the private key publicly. The profile is read into memory on explicit selection; the app does not save a new copy, but the original file must be secured. Use a dedicated client key, not a signing identity. On Android choose Receive direct signed batch; on iOS choose Recevoir un lot directement. Confirm the endpoint and enter the separately verified server certificate pin (certificate-fingerprint server.pem). The mobile client verifies TLS, pin and all signed capsules before importing without replacement. The server serves only the chosen batch, exits after one connection (even if rejected), and may need restarting if a connection fails. No background service, automatic peer enrollment, mobile sending or transfer resumption in this protocol. Private IPv4 LAN, 1 MiB max. Real device tests pending. No production update signing credentials are configured.

The one-shot server waits at most 120 seconds for a connection. Both sides have a 30-second TLS/session I/O deadline (10-second per-operation ceiling); the client also has a 10-second connection timeout. The Linux TLS integration test exercises successful transfer, wrong pins on both sides, hostname mismatch and truncated authenticated response. These are loopback tests, not a physical phone network trial.

## Mobile sender (v0.86)
Open a signed document and select direct share. Select a private sender JSON profile containing exactly bind (the mobile's private IPv4:port), ca_pem, server_cert_pem and server_key_pem. The server certificate must be valid for the hostname used by the receiver. Compare the receiver certificate fingerprint independently and explicitly authorize sharing. Only that selected document is served, not the entire library. Receiver uses the existing receive profile and independently approved server pin. A PC may use receive-text-bundle to save a verified batch; importing into PC history still requires complete ancestry (single-document mobile shares can lack ancestors). The sender reports transmission, not proof of import. The UI requires the user to keep the screen open; no background service or explicit cancellation of the native call yet. One connection with existing deadlines. Profiles contain secret keys; keep them private. Physical mobile-to-mobile and mobile-to-PC trials remain pending.

## Dedicated short-lived pairing profiles (v0.95)
On a trusted PC with OpenSSL installed:
```sh
python tools/pair_devices.py --binary target/release/nexus --endpoint 192.168.1.20:7878 --output private-pair --days 7
```
The IP must be the actual sender's local IP. The tool generates a fresh private CA and separate server/client certificates with appropriate extended key usage, no reuse of existing directories. CA private key is not exported; temporary files are removed, not securely erased. Sender and receiver JSON files contain different private keys. Transfer each only to the corresponding device via a trusted private channel; never commit them or send them publicly. Fingerprints JSON contains public pins; compare independently. On Windows use a directory with private ACLs; Unix files use 0600. Certificates expire after the chosen period (1–30 days). Generate a fresh pair to renew. This is offline provisioning on PC, not QR enrollment, OS keystore integration or automatic discovery trust. Updated mobile receivers use NEXBND02 and need a v0.94+ sender. A receipt is an authenticated peer report, not proof of durable storage against a dishonest peer.

## Direct complete branch sharing (0.99)
The mobile sender may explicitly select a complete branch instead of a single document. The branch is prepared and signature-checked before opening the listener; every available ancestor must be present and the complete batch must fit 1 MiB and 128 capsules. Unrelated revisions are excluded. The same private sender profile, approved recipient certificate and TLS save-receipt protocol apply. Review ancestor content before approving: ancestors can contain sensitive information. No automatic sharing, full-library synchronization or device-level tests are implied.
