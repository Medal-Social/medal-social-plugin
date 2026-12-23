#!/usr/bin/env python3
"""Validate the OpenAI plugin package and build its submission ZIP.

Usage: python3 scripts/build_openai_zip.py [--check] [--with-auth]

The portal refuses sign-in settings in the ZIP when the plugin already has them,
so they are left out. Use --with-auth only to create a new plugin.

Uses only the standard library. Nothing is uploaded. Rules come from:
https://developers.openai.com/plugins/deploy/submission
https://developers.openai.com/plugins/deploy/submission-errors
"""

import json
import re
import struct
import subprocess
import sys
import unicodedata
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
SCHEMAS = "https://agent-plugins.org/schemas/1.0.0/"
MANIFEST_FIELDS = {
    "$schema", "name", "version", "description", "author", "homepage",
    "repository", "license", "keywords", "extensions",
}
CATEGORIES = {
    "Productivity", "Creativity", "Developer Tools", "Business & Operations",
    "Data & Analytics", "Communication", "Education & Research", "Security",
    "Finance", "Healthcare", "Travel", "Entertainment", "Other",
}
# The fields this package uses. Anything else is a typo, or a login that must stay out of the ZIP.
OPENAI_FIELDS = {
    "com.openai": {"interface", "review", "publication"},
    "interface": {
        "displayName", "shortDescription", "longDescription", "developerName", "category",
        "capabilities", "defaultPrompt", "websiteURL", "supportURL", "privacyPolicyURL",
        "termsOfServiceURL", "brandColor", "brandColorDark", "logo", "composerIcon",
    },
    "review": {"test_cases", "demo_recording_url"},
    "test_cases": {"positive", "negative"},
    "publication": {"release_notes", "countries"},
}
CASE_FIELDS = {"description", "prompt", "tools_triggered", "expected_behavior"}
# JSON type of every object and list the checks read, by field name.
FIELD_TYPES = {
    "author": dict, "extensions": dict, "com.openai": dict, "interface": dict,
    "review": dict, "test_cases": dict, "publication": dict, "mcpServers": dict,
    "auth": dict, "client": dict, "keywords": list, "capabilities": list,
    "defaultPrompt": list, "countries": list, "positive": list, "negative": list,
}
# Keys the portal rejects, or that could carry a secret into a public ZIP.
FORBIDDEN_KEYS = {
    "test_credentials", "reviewer_instructions", "clientSecret",
    "client_secret", "headers", "apps", "hooks",
}
SEMVER = re.compile(
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(-(0|[1-9]\d*|\d*[A-Za-z-][\dA-Za-z-]*)(\.(0|[1-9]\d*|\d*[A-Za-z-][\dA-Za-z-]*))*)?"
    r"(\+[\dA-Za-z-]+(\.[\dA-Za-z-]+)*)?"
)


def package_files(root=ROOT):
    """Map each path in the ZIP to its source file."""
    files = {
        "plugin.json": root / "hosts/openai/plugin.json",
        "mcp.json": root / "hosts/openai/mcp.json",
        "assets/logo.png": root / "assets/logo.png",
        "LICENSE": root / "LICENSE",
    }
    # Only tracked files, so local notes and backups never reach a public ZIP.
    try:
        tracked = subprocess.run(
            ["git", "ls-files", "-z", "--", "skills"],
            cwd=root, check=True, capture_output=True, text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        sys.exit("error: run this from a git clone, with git installed")
    for path in filter(None, tracked.split("\0")):
        files[path] = root / path
    return files


def contrast(first, second):
    def luminance(color):
        channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def validate(contents):
    """Return every broken rule for a {zip path: bytes} package."""
    errors = []

    def check(ok, message):
        if not ok:
            errors.append(message)

    def text(value, label, limit, multiline=False):
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{label}: must be non-empty text")
            return
        check(len(value) <= limit, f"{label}: {len(value)} characters, limit {limit}")
        body = value.replace("\n", "") if multiline else value
        check(
            not any(unicodedata.category(c) in {"Cc", "Cf", "Zl", "Zp"} for c in body),
            f"{label}: unsupported characters or line breaks",
        )

    def https(value, label, limit=2048):
        text(value, label, limit)
        parts = urlsplit(value if isinstance(value, str) else "")
        check(
            parts.scheme == "https" and parts.hostname and "@" not in parts.netloc and not parts.fragment
            and not re.search(r"\s", value),
            f"{label}: must be an HTTPS URL without spaces, credentials or fragment",
        )

    def forbidden(value, label):
        if isinstance(value, dict):
            for key, child in value.items():
                check(key not in FORBIDDEN_KEYS, f"{label}.{key}: not allowed in the ZIP")
                forbidden(child, f"{label}.{key}")
        elif isinstance(value, list):
            for child in value:
                forbidden(child, label)

    def wrong_types(value, label):
        for key, child in value.items():
            path, expected = f"{label}.{key}", FIELD_TYPES.get(key)
            if expected and not isinstance(child, expected):
                errors.append(f"{path}: must be {'an object' if expected is dict else 'a list'}")
            elif isinstance(child, dict):
                wrong_types(child, path)
            elif label.endswith(".mcpServers"):
                errors.append(f"{path}: must be an object")
            elif isinstance(child, list):
                kind = dict if key in ("positive", "negative") else str
                check(all(isinstance(item, kind) for item in child), f"{path}: wrong entry type")

    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate field")
        return dict(pairs)

    documents = {}
    for name in ("plugin.json", "mcp.json"):
        try:
            documents[name] = json.loads(contents[name].decode("utf-8"), object_pairs_hook=unique)
        except (KeyError, ValueError) as error:
            return [f"{name}: missing or not valid JSON ({error})"]
        if not isinstance(documents[name], dict):
            return [f"{name}: must be a JSON object"]
        forbidden(documents[name], name)
        wrong_types(documents[name], name)
    if errors:
        return errors
    manifest, mcp = documents["plugin.json"], documents["mcp.json"]

    # Package identity
    check(manifest.get("$schema") == SCHEMAS + "plugin.schema.json", "plugin.json: wrong $schema")
    check(set(manifest) <= MANIFEST_FIELDS, "plugin.json: unknown top-level field")
    check(set(manifest.get("extensions", {})) <= {"com.openai"}, "extensions: unknown field")
    check(set(manifest.get("author", {})) <= {"name", "email", "url"}, "author: unknown field")
    name = str(manifest.get("name", ""))
    check(len(name) <= 64 and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), "name: must be kebab-case, limit 64")
    version = str(manifest.get("version", ""))
    check(len(version) <= 64 and SEMVER.fullmatch(version), "version: must be a semantic version")
    text(manifest.get("description"), "description", 1024, multiline=True)
    author = manifest.get("author", {})
    text(author.get("name"), "author.name", 120)
    text(author.get("email"), "author.email", 320)
    https(author.get("url"), "author.url")
    https(manifest.get("homepage"), "homepage")
    https(manifest.get("repository"), "repository")
    check(len(manifest.get("keywords", [])) <= 25, "keywords: limit 25")

    # Listing
    openai = manifest.get("extensions", {}).get("com.openai", {})
    listing = openai.get("interface", {})
    sections = {"com.openai": openai, **openai, "test_cases": openai.get("review", {}).get("test_cases", {})}
    for section, known in OPENAI_FIELDS.items():
        for field in sorted(set(sections.get(section, {})) - known):
            errors.append(f"{section}.{field}: unknown field")
    for field, limit in (("displayName", 30), ("shortDescription", 30), ("developerName", 80)):
        text(listing.get(field), field, limit)
    text(listing.get("longDescription"), "longDescription", 4000, multiline=True)
    check(str(listing.get("category")) in CATEGORIES, "category: not on OpenAI's list")
    capabilities = listing.get("capabilities", [])
    check(len(capabilities) <= 20, "capabilities: limit 20")
    for value in capabilities:
        text(value, "capabilities", 120)
    prompts = listing.get("defaultPrompt", [])
    check(1 <= len(prompts) <= 3, "defaultPrompt: 1 to 3 required")
    check(len({" ".join(unicodedata.normalize("NFKC", p).split()) for p in prompts}) == len(prompts),
          "defaultPrompt: must be unique")
    for value in prompts:
        text(value, "defaultPrompt", 128)
        check("@" not in value, "defaultPrompt: no @mentions")
    for field in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
        https(listing.get(field), field, 1024)
    for field, background in (("brandColor", "#FFFFFF"), ("brandColorDark", "#212121")):
        color = str(listing.get(field, ""))
        check(re.fullmatch(r"#[0-9A-Fa-f]{6}", color) and contrast(color, background) >= 2,
              f"{field}: must be #RRGGBB with 2:1 contrast against {background}")
    for field in ("logo", "composerIcon"):
        path = str(listing.get(field, ""))
        image = contents.get(path.removeprefix("./"), b"")
        complete = image.startswith(b"\x89PNG\r\n\x1a\n") and image[-8:-4] == b"IEND"
        if not path.startswith("./") or len(image) < 24 or not complete:
            errors.append(f"{field}: must be a ./ path to a complete PNG in the package")
            continue
        width, height = struct.unpack(">II", image[16:24])
        check(width == height and 48 <= width <= 4096 and len(image) <= 5 * 1024**2,
              f"{field}: must be square, 48 to 4096 px, at most 5 MiB")

    # Review and publication
    review = openai.get("review", {})
    if "demo_recording_url" in review:
        https(review["demo_recording_url"], "demo_recording_url")
    cases = review.get("test_cases", {})
    for kind, count in (("positive", 5), ("negative", 3)):
        check(len(cases.get(kind, [])) == count, f"{kind} test cases: exactly {count} required")
        for case in cases.get(kind, []):
            check(set(case) <= CASE_FIELDS, f"{kind} test case: unknown field")
            required = ["description", "prompt", "expected_behavior"]
            if kind == "positive" or "tools_triggered" in case:
                required.append("tools_triggered")
            for field in required:
                text(case.get(field), f"{kind} test case {field}", 4000, multiline=True)
    publication = openai.get("publication", {})
    text(publication.get("release_notes"), "release_notes", 4000, multiline=True)
    countries = publication.get("countries", [])
    check(countries and all(re.fullmatch(r"[A-Z]{2}", c) for c in countries)
          and len(set(countries)) == len(countries),
          "countries: must be a non-empty list of unique uppercase two-letter codes")

    # Remote server and sign-in
    check(mcp.get("$schema") == SCHEMAS + "mcp.schema.json", "mcp.json: wrong $schema")
    check(set(mcp) == {"$schema", "mcpServers"}, "mcp.json: unknown or missing top-level field")
    servers = mcp.get("mcpServers", {})
    check(len(servers) == 1, "mcp.json: exactly one server required")
    for label, server in servers.items():
        check(set(server) == {"type", "url", "extensions"}, f"{label}: unexpected server fields")
        check(server.get("type") == "streamable-http", f"{label}: type must be streamable-http")
        https(server.get("url"), f"{label} url")
        extensions = server.get("extensions", {})
        settings = extensions.get("com.openai", {})
        auth = settings.get("auth", {})
        check(set(extensions) <= {"com.openai"} and set(settings) <= {"auth"}
              and set(auth) <= {"type", "authorizationUrl", "tokenUrl", "registrationUrl", "client"},
              f"{label} extensions: unknown field")
        check(auth.get("type") == "oauth", f"{label} auth.type: must be oauth")
        check(auth.get("client") == {"mode": "dcr"}, f"{label} auth.client: must contain only mode dcr")
        for field in ("authorizationUrl", "tokenUrl", "registrationUrl"):
            https(auth.get(field), f"{label} auth.{field}")

    # Skills
    folders = {path.split("/")[1] for path in contents if path.startswith("skills/") and path.count("/") > 1}
    check(folders, "skills: at least one required")
    skill_names = set()
    for folder in sorted(folders):
        try:
            source = contents.get(f"skills/{folder}/SKILL.md", b"").decode("utf-8")
        except UnicodeDecodeError:
            errors.append(f"skill {folder}: SKILL.md must be UTF-8")
            continue
        match = re.match(r"---\n(.*?)\n---\n(.*)", source, re.S)
        if not match:
            errors.append(f"skill {folder}: SKILL.md with front matter required")
            continue
        # Accept only plain single-line values: no YAML parser in the standard library.
        lines = match[1].split("\n")
        plain = r"[\w-]+: (?!.*(: | #|:$))[A-Za-z0-9].*"
        if not all(re.fullmatch(plain, line) for line in lines):
            errors.append(f"skill {folder}: front matter values must be plain text on one line, without ': ' or ' #'")
            continue
        fields = dict(line.split(": ", 1) for line in lines)
        check(len(fields) == len(lines), f"skill {folder}: duplicate front matter field")
        text(fields.get("name"), f"skill {folder} name", 64)
        check(fields.get("name") == folder and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", folder),
              f"skill {folder}: name must be kebab-case and match its folder")
        text(fields.get("description"), f"skill {folder} description", 1024)
        check(match[2].strip(), f"skill {folder}: instructions are empty")
        check(len(f"{name}:{fields.get('name')}") <= 64, f"skill {folder}: plugin:skill name over 64")
        check(fields.get("name") not in skill_names, f"skill {folder}: duplicate name")
        skill_names.add(fields.get("name"))
    return errors


def without_auth(contents):
    """Drop the sign-in settings, which the portal keeps for an existing plugin."""
    mcp = json.loads(contents["mcp.json"])
    for server in mcp["mcpServers"].values():
        server.pop("extensions")
    return {**contents, "mcp.json": (json.dumps(mcp, indent=2) + "\n").encode()}


def build(contents, target):
    """Write a reproducible ZIP: fixed order, dates and permissions."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w") as archive:
        for path in sorted(contents):
            entry = zipfile.ZipInfo(path, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, contents[path])


def main():
    unknown = sorted(set(sys.argv[1:]) - {"--check", "--with-auth"})
    if unknown:
        sys.exit(f"error: unknown option {', '.join(unknown)}; use --check or --with-auth")
    try:
        contents = {path: source.read_bytes() for path, source in package_files().items()}
    except OSError as error:
        sys.exit(f"error: cannot read {error.filename}: {error.strerror}")
    try:
        errors = validate(contents)
    except (AttributeError, TypeError, ValueError) as error:
        sys.exit(f"error: a manifest field has an unexpected type or value ({error})")
    if errors:
        print("\n".join(f"error: {error}" for error in errors), file=sys.stderr)
        return 1
    if "--check" in sys.argv[1:]:
        print("Package is valid.")
        return 0
    version = json.loads(contents["plugin.json"])["version"]
    suffix = "-with-auth" if "--with-auth" in sys.argv[1:] else ""
    if not suffix:
        contents = without_auth(contents)
    target = ROOT / "dist" / f"medal-social-openai-{version}{suffix}.zip"
    build(contents, target)
    print(f"Built {target.relative_to(ROOT)} with {len(contents)} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
