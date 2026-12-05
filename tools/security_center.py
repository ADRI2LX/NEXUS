"""Local configuration diagnostics; never inspect private documents or key bytes."""
from workspace import esc
from ide_view import form
from workspace_vault import Vault


def status(store, *, publishing=False, trust_policy=False, trusted_only=False, peers=False):
    if store is None:
        mode, session = "disabled", "not_applicable"
    elif isinstance(store, Vault):
        mode, session = "encrypted", "locked" if store.is_locked else "unlocked"
    else:
        mode, session = "standard", "not_applicable"
    return {
        "schema": 1,
        "scope": "local_configuration_only",
        "workspace": {"mode": mode, "session": session},
        "signed_library": {"application_encryption": False, "integrity_audit": "not_performed"},
        "publishing": {"mode": "raw_key_enabled" if publishing else "disabled"},
        "trust": {"configured": bool(trust_policy), "assistant_trusted_only": bool(trusted_only)},
        "peers": {"registry_configured": bool(peers)},
        "transport": {"bind": "loopback", "multi_user_authentication": False},
        "backup": {"verification": "not_performed"},
        "production_certified": False,
    }


def view(report, csrf):
    mode = report["workspace"]["mode"]
    session = report["workspace"]["session"]
    label, description = {
        "disabled": ("Not enabled", "No private project workspace configured in this process."),
        "standard": ("Standard SQLite", "Private project content is not encrypted by NEXUS at rest."),
        "encrypted": ("Encrypted vault", "Authenticated encrypted workspace snapshots; excludes signed knowledge and any legacy plaintext copies."),
    }[mode]
    if mode == "encrypted":
        description += " Session: " + session + "."
    items = [
        ("Private workspace", label, description, "/ide" if mode != "disabled" else None, "Open projects"),
        ("Signed knowledge", "Not encrypted by NEXUS", "Signatures establish integrity relative to a key, not factual truth. This page has not run an audit.", "/integrity", "Run integrity audit"),
        ("Author signing", "Raw key enabled" if report["publishing"]["mode"] == "raw_key_enabled" else "Web publishing disabled",
         "The optional browser publisher uses a dedicated raw key, not an encrypted key vault. Keep private keys outside shared libraries.", "/compose" if report["publishing"]["mode"] == "raw_key_enabled" else None, "Review publishing"),
        ("Local trust", "Policy configured" if report["trust"]["configured"] else "No policy configured",
         "Assistant trusted-only filtering: " + ("enabled" if report["trust"]["assistant_trusted_only"] else "disabled") + ". Configuration does not prove credibility.", "/assistant", "Open assistant"),
        ("Peer exchange", "Registry configured" if report["peers"]["registry_configured"] else "No registry configured",
         "This does not attest a connection, remote identity or transport encryption.", "/network", "Review peers"),
        ("Local service", "Loopback only", "HTTP on a trusted local device; not authenticated multi-user access or a public HTTPS service.", None, ""),
        ("Recovery", "Not verified", "This page does not locate or decrypt backups. Verify an independent encrypted backup using the documented terminal maintenance commands.", None, ""),
        ("Updates", "Manual verification", "Review a signed manifest and package before installing. This page does not verify an update.", "/updates", "Open updates"),
    ]
    body = '<section class="hero"><div class="eyebrow">Privacy &amp; control</div><h1>Security center</h1>'
    body += '<p>Review the protections configured for this local process. No secret keys, document contents or local paths are inspected or displayed.</p></section>'
    body += '<div class="notice">Configuration report only. Not a security audit or production certification. Physical device checks and independent review remain necessary.</div>'
    if mode == "encrypted" and session == "unlocked":
        body += form(csrf, "lock-vault", '<p>Save your edits first. This locks only the private workspace, not the entire local service.</p><button>Lock private workspace</button>')
    body += '<div class="toolgrid">'
    for title, value, detail, link, action in items:
        body += '<section class="panel"><div class="eyebrow">' + esc(title) + '</div><h3>' + esc(value) + '</h3><p>' + esc(detail) + '</p>'
        if link:
            body += '<p><a href="' + esc(link) + '">' + esc(action) + '</a></p>'
        body += '</section>'
    return body + '</div>'
