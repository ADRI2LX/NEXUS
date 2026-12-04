# Security and limitations

NEXUS is an experimental prototype. Do not deploy it for confidential or safety-critical data.

- Keep private signing keys outside shared stores; raw keys are not encrypted.
- Public TCP transport is unauthenticated and unencrypted. Bind to loopback or an isolated trusted network only.
- Revision signatures validate keys and integrity, not human identity, factual truth or content safety.
- Locally controlled trust policies are not a global reputation network.
- Object directories must be controlled by trusted local users; concurrent hostile filesystem mutation is not supported.
- Web reader binds to loopback, escapes untrusted content, and is read-only; not a multi-tenant server.
- Wasm verification limits memory and fuel and supplies no host functions. It still requires audit and external isolation before running untrusted production workloads.
- Local model integration is optional; generated output is explicitly unverified. No automatic actions or training.
- Report vulnerabilities privately to the repository owner before public disclosure if they expose real users.

- v0.8 adds mutual TLS on separate serve-tls/pull-tls commands. It authenticates certificates and encrypts traffic, but access control remains at store granularity, revocation is external, and the legacy public transport remains plaintext.
