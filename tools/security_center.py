"""Local configuration and file metadata diagnostics; never read private contents."""
import os
import stat
from pathlib import Path
from workspace import esc
from ide_view import form
from workspace_vault import Vault


def file_status(path, *, expected_size=None):
    """Non-invasive point-in-time metadata only; never follow a final symlink."""
    if path is None:
        return "not_configured"
    try:
        info = Path(path).lstat()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unavailable"
    if not stat.S_ISREG(info.st_mode):
        return "not_regular"
    if expected_size is not None and info.st_size != expected_size:
        return "unexpected_size"
    if os.name == "posix":
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            return "permissions_warning"
        return "private_posix"
    return "acl_not_checked"


def status(store, *, publishing=False, signing_key=None, trust_policy=False, trusted_only=False, peers=False, private_library=None):
    if store is None:
        mode, session = "disabled", "not_applicable"
    elif isinstance(store, Vault):
        mode, session = "encrypted", "locked" if store.is_locked else "unlocked"
    else:
        mode, session = "standard", "not_applicable"
    return {
        "schema": 2,
        "scope": "local_configuration_and_file_metadata",
        "workspace": {"mode": mode, "session": session},
        "file_metadata": {"workspace": file_status(store.path if store is not None else None),
                          "signing_key": file_status(signing_key, expected_size=32) if publishing else "not_configured"},
        "signed_library": {"application_encryption": False, "integrity_audit": "not_performed"},
        "private_signed_library": {"configured": private_library is not None, "session": ("locked" if private_library.is_locked else "unlocked") if private_library is not None else "not_applicable", "protected_author_configured": bool(private_library.author) if private_library is not None else False, "file_metadata": file_status(private_library.path if private_library is not None else None)},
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
    metadata = {
        "not_configured": "Not configured",
        "missing": "File missing",
        "unavailable": "Metadata unavailable",
        "not_regular": "Not a regular file",
        "unexpected_size": "Unexpected file size",
        "permissions_warning": "File ownership or permissions warning",
        "private_posix": "Owner-only POSIX permissions observed",
        "acl_not_checked": "Regular file; Windows ACL not checked",
    }
    if mode == "encrypted":
        description += " Session: " + session + "."
    description += " File: " + metadata[report["file_metadata"]["workspace"]] + "."
    items = [
        ("Private workspace", label, description, "/ide" if mode != "disabled" else None, "Open projects"),
        ("Signed knowledge", "Not encrypted by NEXUS", "Signatures establish integrity relative to a key, not factual truth. This page has not run an audit.", "/integrity", "Run integrity audit"),
        ("Private signed library", "Session: "+report.get("private_signed_library",{}).get("session","not_applicable"), "Separate encrypted library. This status does not decrypt or audit documents. Protected author configured: "+str(report.get("private_signed_library",{}).get("protected_author_configured",False))+".", "/private-library", "Open private library"),
        ("Author signing", "Raw key enabled" if report["publishing"]["mode"] == "raw_key_enabled" else "Web publishing disabled",
         "The optional browser publisher uses a dedicated raw key, not an encrypted key vault. Keep private keys outside shared libraries. File: " + metadata[report["file_metadata"]["signing_key"]] + ".", "/compose" if report["publishing"]["mode"] == "raw_key_enabled" else None, "Review publishing"),
        ("Local trust", "Policy configured" if report["trust"]["configured"] else "No policy configured",
         "Assistant trusted-only filtering: " + ("enabled" if report["trust"]["assistant_trusted_only"] else "disabled") + ". Configuration does not prove credibility.", "/assistant", "Open assistant"),
        ("Peer exchange", "Registry configured" if report["peers"]["registry_configured"] else "No registry configured",
         "This does not attest a connection, remote identity or transport encryption.", "/network", "Review peers"),
        ("Local service", "Loopback only", "HTTP on a trusted local device; not authenticated multi-user access or a public HTTPS service.", None, ""),
        ("Recovery", "Not verified", "This page does not locate or decrypt backups. Verify an independent encrypted backup using the documented terminal maintenance commands.", None, ""),
        ("Updates", "Manual verification", "Review a signed manifest and package before installing. This page does not verify an update.", "/updates", "Open updates"),
    ]
    body = '<section class="hero"><div class="eyebrow">Privacy &amp; control</div><h1>Security center</h1>'
    body += '<p>Review the protections configured for this local process. Only configured file metadata is checked; no key bytes, document contents or local paths are displayed.</p></section>'
    body += '<div class="notice">Configuration and file metadata report only. Not a security audit or production certification. Physical device checks and independent review remain necessary.</div>'
    if mode == "encrypted" and session == "unlocked":
        body += form(csrf, "lock-vault", '<p>Save your edits first. This locks only the private workspace, not the entire local service.</p><button>Lock private workspace</button>')
    body += '<p><a href="/api/v1/security" download="nexus-security.json">Export redacted JSON report</a></p>'
    body += '<div class="toolgrid">'
    for title, value, detail, link, action in items:
        body += '<section class="panel"><div class="eyebrow">' + esc(title) + '</div><h3>' + esc(value) + '</h3><p>' + esc(detail) + '</p>'
        if link:
            body += '<p><a href="' + esc(link) + '">' + esc(action) + '</a></p>'
        body += '</section>'
    return body + '</div>'
