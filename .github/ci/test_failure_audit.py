"""Offline regression tests for selective failed-build analysis and request dedup."""

import hashlib
import json
import os
import contextlib
import io
import sys
from pathlib import Path
import tempfile
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import failure_audit as audit
import package_updates


class FailureAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old_cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, self.old_cwd)
        self.label = "opendeck-core"
        self.path = self.root / "src/packages/opendeck/default.nix"
        self.path.parent.mkdir(parents=True)
        self.path.write_text("""version = "2.14.2";
src = fetchFromGitHub {
  owner = "nekename";
  repo = "OpenDeck";
  tag = "v${finalAttrs.version}";
};
patches = [
  ./patches/0001-source.patch
];
""")
        self.patch = self.path.parent / "patches/0001-source.patch"
        self.patch.parent.mkdir()
        self.patch.write_text("""diff --git a/src-tauri/src/encoder_layouts.rs b/src-tauri/src/encoder_layouts.rs
--- a/src-tauri/src/encoder_layouts.rs
+++ b/src-tauri/src/encoder_layouts.rs
@@ -1,1 +1,1 @@
-let x = 1;
+let x = 2;
""")
        self.update_patch = b"""diff --git a/src/packages/opendeck/default.nix b/src/packages/opendeck/default.nix
--- a/src/packages/opendeck/default.nix
+++ b/src/packages/opendeck/default.nix
@@ -1,3 +1,3 @@
-version = "2.14.2";
+version = "2.15.0";
 src = fetchFromGitHub {
   owner = "nekename";
"""
        self.update_path = self.root / "updates/updates-x86_64-linux/patches/core.patch"
        self.update_path.parent.mkdir(parents=True)
        self.update_path.write_bytes(self.update_patch)
        self.record = {
            "id": "core",
            "label": self.label,
            "system": "x86_64-linux",
            "status": "changed",
            "sha256": hashlib.sha256(self.update_patch).hexdigest(),
        }
        self.target = {
            "id": "opendeck",
            "label": "opendeck",
            "system": "x86_64-linux",
            "attr": "packages.x86_64-linux.opendeck",
            "patches": [self.record],
        }
        self.prepared_path = self.root / "prepared.json"
        self.build_path = self.root / "builds/build-opendeck-x86_64-linux/result.json"
        self.build_path.parent.mkdir(parents=True)
        self.prepared = {
            "updateResults": [self.record],
            "errors": [],
            "opendeck": [self.target],
            "plugins": [],
        }

    def select(self, excerpt, phase="nix-build"):
        # Each fixture's checked-in source is the base. The updater artifacts
        # remain outside the Git index, just as on the real finalizer.
        for args in (
            ("init", "-q"),
            ("add", "src"),
            (
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--allow-empty",
                "-qm",
                "base",
            ),
        ):
            subprocess.run(["git", *args], check=True, capture_output=True)
        self.prepared_path.write_text(json.dumps(self.prepared))
        self.build_path.write_text(
            json.dumps(
                {
                    "id": "opendeck",
                    "label": "opendeck",
                    "system": "x86_64-linux",
                    "attr": "packages.x86_64-linux.opendeck",
                    "phase": phase,
                    "status": "failed",
                    "error": "nix build exited with 1",
                    "errorExcerpt": excerpt,
                }
            )
        )
        return audit.select(
            self.prepared_path, self.root / "updates", self.root / "builds"
        )

    def test_rejects_unrelated_build_error(self):
        self.assertEqual(
            self.select("error: network unavailable while fetching dependency"), []
        )

    def test_rejects_updater_or_non_native_failure(self):
        self.assertEqual(self.select("Hunk #1 FAILED", phase="apply-update-patch"), [])

    def test_rejects_source_hash_only_update(self):
        self.update_path.write_bytes(self.update_patch.replace(b"2.15.0", b"2.14.2"))
        self.prepared["updateResults"][0]["sha256"] = hashlib.sha256(
            self.update_path.read_bytes()
        ).hexdigest()
        self.assertEqual(self.select("Hunk #1 FAILED"), [])

    def test_patch_application_selects_exactly_one_candidate(self):
        selected = self.select(
            "patching file src-tauri/src/encoder_layouts.rs\nHunk #1 FAILED at 30"
        )
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["reason"], "patch application")

    def test_compiler_diagnostic_must_reference_patched_path(self):
        self.assertEqual(
            self.select("error[E0308]: mismatched types\n --> unrelated.rs:3:2"), []
        )
        self.assertEqual(
            self.select(
                "src-tauri/src/encoder_layouts.rs\n"
                "error[E0308]: mismatched types\n --> unrelated.rs:3:2"
            ),
            [],
        )
        selected = self.select(
            "error[E0308]: mismatched types\n --> src-tauri/src/encoder_layouts.rs:3:2"
        )
        self.assertEqual(len(selected), 1)
        self.assertIn("compiler", selected[0]["reason"])

    def test_same_code_different_log_has_same_fingerprint(self):
        a = self.select("Hunk #1 FAILED at 30")[0]["fingerprint"]
        b = self.select("Hunk #2 FAILED at 40")[0]["fingerprint"]
        self.assertEqual(a, b)
        self.patch.write_text(
            self.patch.read_text() + "\n# changed downstream source patch\n"
        )
        c = self.select("Hunk #2 FAILED at 40")[0]["fingerprint"]
        self.assertNotEqual(a, c)

    def test_combined_sources_skip_ambiguous_patch_failure(self):
        companion = {
            "id": "starter",
            "label": "nekename/starterpack",
            "sha256": "c" * 64,
        }
        self.target["patches"].append(companion)
        self.assertEqual(self.select("Hunk #1 FAILED"), [])

    def add_starter_companion(self, patch_name=None):
        derivation = self.root / "src/packages/plugins/nekename/starterpack/default.nix"
        derivation.parent.mkdir(parents=True)
        derivation.write_text('version = "2.14.2";\n# fixture\n')
        if patch_name:
            path = derivation.parent / "patches" / patch_name
            path.parent.mkdir()
            path.write_text(self.patch.read_text())
            with derivation.open("a") as f:
                f.write(f"patches = [ ./patches/{patch_name} ];\n")
        name = derivation.relative_to(self.root).as_posix()
        change = (
            f"diff --git a/{name} b/{name}\n--- a/{name}\n+++ b/{name}\n"
            '@@ -1,2 +1,2 @@\n-version = "2.14.2";\n+version = "2.15.0";\n # fixture\n'
        ).encode()
        (self.update_path.parent / "starter.patch").write_bytes(change)
        record = {
            "id": "starter",
            "label": "nekename/starterpack",
            "system": "x86_64-linux",
            "status": "changed",
            "sha256": hashlib.sha256(change).hexdigest(),
        }
        self.target["patches"].append(record)
        self.prepared["updateResults"].append(record)

    def test_combined_sources_select_named_failed_patch(self):
        self.add_starter_companion()
        store = "/nix/store/" + "a" * 32 + "-"
        for prefix in ("opendeck-core> ", "       > ", ""):
            with self.subTest(prefix=prefix):
                selected = self.select(
                    "\n".join(
                        prefix + line
                        for line in (
                            f"applying patch {store}earlier.patch",
                            "Hunk #1 succeeded at 12 with fuzz 1.",
                            f"applying patch {store}{self.patch.name}",
                            "patching file src-tauri/src/encoder_layouts.rs",
                            "Hunk #2 FAILED at 387.",
                        )
                    )
                )
                self.assertEqual([item["package"] for item in selected], [self.label])
                self.assertEqual(selected[0]["reason"], "patch application")

    def test_combined_sources_do_not_attribute_earlier_or_other_stream_patch(self):
        self.add_starter_companion("starter.patch")
        store = "/nix/store/" + "a" * 32 + "-"
        for excerpt in (
            f"opendeck-core> applying patch {store}{self.patch.name}\n"
            f"opendeck-core> applying patch {store}other.patch\n"
            "opendeck-core> Hunk #2 FAILED at 387.",
            f"opendeck-core> applying patch {store}{self.patch.name}\n"
            "starter> Hunk #2 FAILED at 387.",
            f"opendeck-core> applying patch {store}{self.patch.name}\n"
            "opendeck-core> Running phase: buildPhase\n"
            "opendeck-core> Hunk #2 FAILED at 387.",
        ):
            with self.subTest(excerpt=excerpt):
                self.assertEqual(self.select(excerpt), [])

    def test_combined_sources_skip_duplicate_patch_basename(self):
        self.add_starter_companion(self.patch.name)
        store = "/nix/store/" + "a" * 32 + "-"
        self.assertEqual(
            self.select(
                f"opendeck-core> applying patch {store}{self.patch.name}\n"
                "opendeck-core> Hunk #2 FAILED at 387."
            ),
            [],
        )

    def test_removed_patch_is_not_diagnosed_as_active(self):
        change = (
            self.update_patch
            + b"@@ -6,4 +6,3 @@\n };\n patches = [\n-  ./patches/0001-source.patch\n ];\n"
        )
        self.update_path.write_bytes(change)
        self.record["sha256"] = hashlib.sha256(change).hexdigest()
        store = "/nix/store/" + "a" * 32 + "-"
        self.assertEqual(
            self.select(f"applying patch {store}{self.patch.name}\nHunk #1 FAILED"), []
        )
        context = audit.audit.proposed_patch_context(self.record["label"], change)
        self.assertTrue(context["before"]["patches"])
        self.assertFalse(context["after"]["patches"])

    def test_new_issue_number_does_not_depend_on_search_indexing(self):
        with patch.dict(os.environ, {"ISSUE_NUMBER": "123"}):
            with patch.object(
                audit, "gh", side_effect=AssertionError("unexpected search")
            ):
                self.assertEqual(audit.issue_number(), 123)

    def test_retryable_reservation_reuses_comment_and_success_is_terminal(self):
        candidates = self.select("Hunk #1 FAILED")
        path = self.root / "candidates.json"
        out = self.root / "reserved.json"
        results = self.root / "reviews.json"
        path.write_text(json.dumps(candidates))
        digest = candidates[0]["fingerprint"]
        previous = ""
        posts = []

        def fake_gh(*args):
            nonlocal previous
            if args[:2] == ("issue", "list"):
                return json.dumps(
                    [{"number": 12, "title": "Automated package update failures"}]
                )
            if "--paginate" in args:
                return json.dumps({"id": 99, "body": previous}) if previous else ""
            if "POST" in args:
                previous = args[-1][5:]
                posts.append(previous)
                return json.dumps({"id": 99})
            if "PATCH" in args:
                previous = (
                    Path(args[-1][6:]).read_text()
                    if args[-1].startswith("body=@")
                    else args[-1][5:]
                )
                return "{}"
            raise AssertionError(args)

        with (
            patch.object(audit, "gh", side_effect=fake_gh),
            patch.dict(
                os.environ,
                {"GH_REPO": "example/nix-opendeck", "APP_BOT_LOGIN": "bot[bot]"},
            ),
        ):
            audit.reserve(path, out)
            self.assertEqual(json.loads(out.read_text())[0]["attempt"], 1)
            with patch.object(
                audit,
                "diagnose",
                side_effect=audit.audit.TransientGeminiError("HTTP 503"),
            ):
                audit.review(out, results)
            audit.publish(out, results)
            self.assertTrue(previous.startswith(audit.marker(digest, "retryable", 1)))
            audit.reserve(path, out)
            item = json.loads(out.read_text())[0]
            self.assertEqual((item["comment_id"], item["attempt"]), (99, 2))
            with patch.object(audit, "diagnose", return_value="review"):
                audit.review(out, results)
            audit.publish(out, results)
            self.assertTrue(previous.startswith(audit.marker(digest, "done", 2)))
            audit.reserve(path, out)
            self.assertEqual(json.loads(out.read_text()), [])
        self.assertEqual(len(posts), 1)

    def test_model_body_cannot_forge_a_reservation(self):
        digest = "a" * 64
        comment = {
            "id": 99,
            "body": "unrelated bot comment\n" + audit.marker(digest, "done", 1),
        }
        with patch.object(audit, "gh", return_value=json.dumps(comment)):
            self.assertEqual(
                audit.prior_reservations("example/repo", 12, "bot[bot]"), {}
            )

    def test_pending_and_retryable_reservations_are_bounded(self):
        candidates = self.select("Hunk #1 FAILED")
        path = self.root / "candidates.json"
        out = self.root / "reserved.json"
        path.write_text(json.dumps(candidates))
        digest = candidates[0]["fingerprint"]
        for status in ("pending", "retryable", "unavailable", "done"):
            with self.subTest(status=status):
                comment = {"id": 99, "body": audit.marker(digest, status, 3)}
                with (
                    patch.object(audit, "gh", return_value=json.dumps(comment)) as gh,
                    patch.dict(
                        os.environ,
                        {
                            "GH_REPO": "example/repo",
                            "APP_BOT_LOGIN": "bot[bot]",
                            "ISSUE_NUMBER": "12",
                        },
                    ),
                ):
                    audit.reserve(path, out)
                    self.assertEqual(json.loads(out.read_text()), [])
                    self.assertEqual(gh.call_count, 1)

    def test_partial_reservations_can_be_published_after_later_failure(self):
        first = self.select("Hunk #1 FAILED")[0]
        second = first | {"fingerprint": "f" * 64}
        candidates = self.root / "candidates.json"
        reservations = self.root / "reservations.json"
        candidates.write_text(json.dumps([first, second]))

        published = []

        def fake_gh(*args):
            if "--paginate" in args:
                return ""
            if "POST" in args:
                if audit.marker(first["fingerprint"]) in args[-1]:
                    return json.dumps({"id": 99})
                raise subprocess.CalledProcessError(1, args)
            if "PATCH" in args:
                published.append(args)
                return "{}"
            raise AssertionError(args)

        with (
            patch.object(audit, "gh", side_effect=fake_gh),
            patch.dict(
                os.environ,
                {
                    "GH_REPO": "example/nix-opendeck",
                    "APP_BOT_LOGIN": "bot[bot]",
                    "ISSUE_NUMBER": "12",
                },
            ),
        ):
            with self.assertRaises(subprocess.CalledProcessError):
                audit.reserve(candidates, reservations)
            saved = json.loads(reservations.read_text())
            self.assertEqual([item["comment_id"] for item in saved], [99])
            # The workflow's always() guarded publication can finish this
            # reservation even though the following POST failed.
            audit.publish(reservations, self.root / "missing-reviews.json")
        self.assertEqual(len(published), 1)


class DiagnosticCaptureTests(unittest.TestCase):
    def test_failed_updater_retains_diagnostic_excerpt(self):
        with patch.object(
            package_updates,
            "logged_build",
            return_value=(1, "updater failed to fetch source"),
        ):
            result = package_updates.run("nix-update", "example", check=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed to fetch", result.errorExcerpt)

    def test_failed_build_streams_and_captures_bounded_excerpt(self):
        command = 'import sys; print("ok"); print("\\x1b[31mHunk #1 FAILED\\x1b[0m", file=sys.stderr); sys.exit(1)'
        with contextlib.redirect_stdout(io.StringIO()):
            code, excerpt = package_updates.logged_build(sys.executable, "-c", command)
        self.assertEqual(code, 1)
        self.assertIn("Hunk #1 FAILED", excerpt)
        self.assertNotIn("\x1b", excerpt)
        self.assertLessEqual(len(excerpt), 10000)

    def test_platform_dependency_failure_preserves_captured_stderr(self):
        target = {
            "id": "example",
            "label": "example",
            "system": "x86_64-linux",
            "attr": "packages.x86_64-linux.example",
            "patches": [],
        }
        error = subprocess.CalledProcessError(
            1,
            ["nix", "eval"],
            output=b"evaluation output",
            stderr=b"\x1b[31merror: dependency updater failed\x1b[0m",
        )
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.dict(os.environ, {"TARGET": json.dumps(target)}),
            patch.object(package_updates, "update_platform_deps", side_effect=error),
        ):
            result = Path(temp) / "result.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = package_updates.build(
                    SimpleNamespace(updates=temp, output=result)
                )
            report = json.loads(result.read_text())
        self.assertEqual(code, 1)
        self.assertEqual(report["phase"], "platform-dependencies")
        self.assertIn("dependency updater failed", report["errorExcerpt"])
        self.assertNotIn("\x1b", report["errorExcerpt"])

    def test_issue_always_includes_excerpt(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "state.json"
            output = Path(temp) / "issue.md"
            state.write_text(
                json.dumps(
                    {
                        "packageFailures": ["opendeck: failed"],
                        "failedPackages": ["opendeck"],
                        "failureDiagnostics": [
                            {
                                "label": "opendeck",
                                "system": "x86_64-linux",
                                "phase": "nix-build",
                                "error": "nix build exited with 1",
                                "excerpt": "Hunk #1 FAILED",
                            }
                        ],
                    }
                )
            )
            package_updates.render_failure_issue(state, output)
            body = output.read_text()
            self.assertIn("Hunk #1 FAILED", body)
            self.assertIn("### Diagnostic excerpts", body)
            self.assertIn("nix-opendeck-package-update-failures", body)
            self.assertEqual(
                package_updates.previous_failed_packages(body), {"opendeck"}
            )


if __name__ == "__main__":
    unittest.main()
