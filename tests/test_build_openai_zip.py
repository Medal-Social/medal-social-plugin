import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_openai_zip as package


class OpenAIPackageTest(unittest.TestCase):
    def setUp(self):
        self.contents = {p: s.read_bytes() for p, s in package.package_files().items()}

    def errors_after(self, path, change):
        document = json.loads(self.contents[path])
        change(document)
        return package.validate({**self.contents, path: json.dumps(document).encode()})

    def test_package_is_valid(self):
        self.assertEqual(package.validate(self.contents), [])

    def test_version_matches_the_other_hosts(self):
        ours = json.loads(self.contents["plugin.json"])
        for host in (".claude-plugin", ".cursor-plugin"):
            other = json.loads((package.ROOT / host / "plugin.json").read_text())
            self.assertEqual(ours["version"], other["version"])

    def test_server_address_matches_the_shared_config(self):
        ours = json.loads(self.contents["mcp.json"])["mcpServers"]["medal-social"]["url"]
        shared = json.loads((package.ROOT / "mcp.json").read_text())["mcpServers"]["medal-social"]["url"]
        self.assertEqual(ours, shared)

    def test_rejects_broken_rules(self):
        openai = lambda d: d["extensions"]["com.openai"]
        auth = lambda d: d["mcpServers"]["medal-social"]["extensions"]["com.openai"]["auth"]
        cases = {
            "shortDescription": ("plugin.json", lambda d: openai(d)["interface"].update(shortDescription="x" * 31)),
            "category": ("plugin.json", lambda d: openai(d)["interface"].update(category="Marketing")),
            "supportURL": ("plugin.json", lambda d: openai(d)["interface"].update(supportURL="http://example.com")),
            "repository": ("plugin.json", lambda d: d.update(repository="https://a:b@github.com/x")),
            "websiteURL": ("plugin.json", lambda d: openai(d)["interface"].update(websiteURL="https://:x@example.com")),
            "termsOfServiceURL": ("plugin.json", lambda d: openai(d)["interface"].update(termsOfServiceURL="https://example.com/a ")),
            "demo_recording_url": ("plugin.json", lambda d: openai(d)["review"].update(demo_recording_url="http://example.com")),
            "brandColorDark": ("plugin.json", lambda d: openai(d)["interface"].update(brandColorDark="#222222")),
            "keywords: must be a list": ("plugin.json", lambda d: d.update(keywords="marketing")),
            "author: must be an object": ("plugin.json", lambda d: d.update(author="Medal Social")),
            "medal-social: must be an object": ("mcp.json", lambda d: d["mcpServers"].update({"medal-social": []})),
            "category: not": ("plugin.json", lambda d: openai(d)["interface"].update(category=["Finance"])),
            "positive": ("plugin.json", lambda d: openai(d)["review"]["test_cases"]["positive"].pop()),
            "test_credentials": ("plugin.json", lambda d: openai(d)["review"].update(test_credentials="x")),
            "review.test_account: unknown field": ("plugin.json", lambda d: openai(d)["review"].update(test_account={"password": "x"})),
            "positive test case: unknown field": ("plugin.json", lambda d: openai(d)["review"]["test_cases"]["positive"][0].update(password="x")),
            "defaultPrompts: unknown field": ("plugin.json", lambda d: openai(d)["interface"].update(defaultPrompts=[])),
            "defaultPrompt: 1 to 3": ("plugin.json", lambda d: openai(d)["interface"].pop("defaultPrompt")),
            "extensions: unknown field": ("plugin.json", lambda d: d["extensions"].update(test_account={"password": "x"})),
            "author: unknown field": ("plugin.json", lambda d: d["author"].update(password="x")),
            "medal-social extensions: unknown field": ("mcp.json", lambda d: auth(d).update(password="x")),
            "negative test case expected_behavior": ("plugin.json", lambda d: openai(d)["review"]["test_cases"]["negative"][0].pop("expected_behavior")),
            "countries": ("plugin.json", lambda d: openai(d)["publication"].update(countries=[])),
            "registrationUrl": ("mcp.json", lambda d: auth(d).pop("registrationUrl")),
            "client_secret": ("mcp.json", lambda d: auth(d)["client"].update(client_secret="x")),
        }
        for expected, (path, change) in cases.items():
            with self.subTest(expected):
                self.assertTrue(any(expected in e for e in self.errors_after(path, change)))

    def test_untracked_skill_files_are_left_out(self):
        note = package.ROOT / "skills/medal-branded-email/untracked-test-note.md"
        note.write_text("private")
        self.addCleanup(note.unlink)
        self.assertEqual(set(package.package_files()), set(self.contents))

    def test_rejects_front_matter_that_yaml_reads_differently(self):
        path = "skills/medal-branded-email/SKILL.md"
        for value in ("description: >-\n  Folded text", "description: Wrapped\n  text",
                      'description: ""', "description: Use for email: drafts", "description: Text # comment"):
            with self.subTest(value):
                source = f"---\nname: medal-branded-email\n{value}\n---\nBody\n".encode()
                errors = package.validate({**self.contents, path: source})
                self.assertTrue(any("one line" in e for e in errors))

    def test_rejects_duplicate_skill_fields_and_a_truncated_logo(self):
        source = b"---\nname: a\ndescription: One\ndescription: Two\n---\nBody\n"
        errors = package.validate({
            **self.contents,
            "skills/medal-branded-email/SKILL.md": source,
            "assets/logo.png": self.contents["assets/logo.png"][:-100],
        })
        for expected in ("duplicate front matter", "match its folder", "logo: must be"):
            self.assertTrue(any(expected in e for e in errors))

    def test_rejects_duplicate_json_fields_and_other_encodings(self):
        doubled = self.contents["mcp.json"].replace(b'"type": "oauth",', b'"type": "oauth", "type": "oauth",')
        self.assertIn("duplicate field", package.validate({**self.contents, "mcp.json": doubled})[0])
        utf16 = self.contents["plugin.json"].decode().encode("utf-16")
        self.assertIn("not valid JSON", package.validate({**self.contents, "plugin.json": utf16})[0])
        path = "skills/medal-branded-email/SKILL.md"
        errors = package.validate({**self.contents, path: self.contents[path] + b"\xf8"})
        self.assertTrue(any("UTF-8" in e for e in errors))

    def test_unknown_options_stop_the_build(self):
        with mock.patch.object(sys, "argv", ["build", "--with-oauth"]), self.assertRaises(SystemExit) as stop:
            package.main()
        self.assertIn("unknown option --with-oauth", str(stop.exception))

    def test_sign_in_settings_can_be_left_out(self):
        servers = json.loads(package.without_auth(self.contents)["mcp.json"])["mcpServers"]
        self.assertEqual(set(servers["medal-social"]), {"type", "url"})

    def test_zip_is_reproducible_with_the_manifest_at_its_root(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder, "a.zip"), Path(folder, "b.zip")
            package.build(self.contents, first)
            package.build(self.contents, second)
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with zipfile.ZipFile(first) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(set(archive.namelist()), set(self.contents))
                self.assertIn("plugin.json", archive.namelist())


if __name__ == "__main__":
    unittest.main()
