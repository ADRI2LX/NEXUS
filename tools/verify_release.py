"""Verify unsigned desktop build evidence against an independently expected build.

This detects corruption and metadata mix-ups; it does not authenticate a publisher.
Use a trusted build directory and independently trusted expected source commit.
"""
import argparse
import hashlib
import hmac
import json
from pathlib import Path
import re
import stat

MAX_RECORD = 8192
MAX_ARCHIVE = 3 * 1024**3
FIELDS = {"format", "version", "platform", "commit", "artifact", "bytes", "sha256", "signed"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate evidence field")
        result[key] = value
    return result


def regular_file(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ValueError("regular non-symlink file required: " + path.name)


def verify(directory, version, platform, commit):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("invalid expected version")
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("invalid expected commit")
    if platform not in ("windows", "linux", "macos"):
        raise ValueError("invalid expected platform")
    root = Path(directory).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("directory required")
    name = f"NEXUS-{version}-{platform}" + (".zip" if platform == "windows" else ".tar.gz")
    evidence = root / (name + ".json")
    archive = root / name
    regular_file(evidence)
    with evidence.open("rb") as stream:
        raw = stream.read(MAX_RECORD + 1)
    if len(raw) > MAX_RECORD:
        raise ValueError("evidence too large")
    record = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    if not isinstance(record, dict) or set(record) != FIELDS:
        raise ValueError("invalid evidence fields")
    expected = {
        "format": "nexus-build-evidence-v1", "version": version, "platform": platform,
        "commit": commit, "artifact": name,
    }
    if any(record[key] != value for key, value in expected.items()) or record["signed"] is not False:
        raise ValueError("unexpected build identity or signature claim")
    size, digest = record["bytes"], record["sha256"]
    if type(size) is not int or not 0 < size <= MAX_ARCHIVE:
        raise ValueError("invalid archive size")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid SHA-256")
    regular_file(archive)
    hasher = hashlib.sha256()
    total = 0
    with archive.open("rb") as stream:
        while True:
            chunk = stream.read(min(1024 * 1024, size - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > size:
                raise ValueError("archive exceeds expected size")
            hasher.update(chunk)
    if total != size or not hmac.compare_digest(hasher.hexdigest(), digest):
        raise ValueError("archive size or SHA-256 mismatch")
    return {"artifact": name, "commit": commit, "bytes": total,
            "sha256": digest, "integrity_verified": True, "publisher_authenticated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--platform", required=True, choices=("windows", "linux", "macos"))
    parser.add_argument("--commit", required=True)
    args = parser.parse_args()
    try:
        result = verify(args.directory, args.version, args.platform, args.commit)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Release verification failed: {error}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
