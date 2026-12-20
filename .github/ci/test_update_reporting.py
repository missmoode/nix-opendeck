"""Offline regressions for incident history, log capture and Gemini backoff."""

import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import failure_history as history
import package_updates
import upstream_compatibility as audit


class HistoryTests(unittest.TestCase):
    def state(self, excerpt):
        return {
            "packageFailures": ["opendeck-core: build failed"],
            "failedPackages": ["opendeck-core"],
            "failureDiagnostics": [
                {
                    "label": "opendeck-core",
                    "system": "x86_64-linux",
                    "phase": "platform-dependencies",
                    "error": "hook failed",
                    "excerpt": excerpt,
                }
            ],
        }

    def test_store_and_temp_paths_do_not_create_new_history(self):
        one = self.state(
            "FileNotFoundError: /nix/store/"
            + "a" * 32
            + "-hook /home/runner/work/_temp/result.edits.json"
        )
        two = self.state(
            "FileNotFoundError: /nix/store/"
            + "b" * 32
            + "-hook /Users/runner/work/_temp/result.edits.json"
        )
        self.assertEqual(history.fingerprint(one), history.fingerprint(two))
        self.assertNotEqual(
            history.fingerprint(one), history.fingerprint(self.state("other failure"))
        )

    def test_history_archives_previous_diagnostics_and_preserves_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "state.json"
            issue = Path(temp) / "issue.md"
            prior = Path(temp) / "prior.md"
            old = self.state(
                "FileNotFoundError: result.edits.json\n```\n" + history.CURRENT_END
            )
            package_updates.save(state, old)
            with patch.dict(os.environ, {"BASE_SHA": "a" * 40, "GITHUB_RUN_ID": "12"}):
                package_updates.render_failure_issue(state, issue)
            prior.write_text(issue.read_text())
            self.assertEqual(
                len(
                    history.blocks(
                        prior.read_text(), history.CURRENT_BEGIN, history.CURRENT_END
                    )
                ),
                1,
            )
            self.assertIn("FileNotFoundError: result.edits.json", prior.read_text())
            package_updates.save(state, self.state("Hunk #2 FAILED"))
            with patch.dict(os.environ, {"BASE_SHA": "b" * 40, "GITHUB_RUN_ID": "13"}):
                package_updates.render_failure_issue(state, issue, prior)
            body = issue.read_text()
            self.assertIn("Previous failures (1)", body)
            self.assertIn("a" * 40, body)
            self.assertIn("b" * 40, body)
            self.assertLess(
                body.index("FileNotFoundError"), body.index("Hunk #2 FAILED")
            )
            self.assertEqual(
                package_updates.previous_failed_packages(body), {"opendeck-core"}
            )
            prior.write_text(body)
            package_updates.render_failure_issue(state, issue, prior)
            self.assertIn("Previous failures (1)", issue.read_text())

    def test_history_is_bounded_and_malformed_history_fails_closed(self):
        state = self.state("new failure")
        marker = "<!-- nix-opendeck-package-update-failures:" + "a" * 64 + " -->"
        old = marker + "\n" + history.CURRENT_BEGIN + "\nnewest\n" + history.CURRENT_END
        old += "\n" + "\n".join(
            history.render_history([str(i) * 1000 for i in range(20)])
        )
        entries = history.history(old, history.fingerprint(state))
        self.assertEqual(entries[0], "newest")
        self.assertLessEqual(len(entries), history.MAX_HISTORY_ENTRIES)
        self.assertLessEqual(sum(map(len, entries)), history.MAX_HISTORY_CHARS)
        with self.assertRaises(ValueError):
            history.history(
                old + "\n" + history.CURRENT_END, history.fingerprint(state)
            )


class HookTests(unittest.TestCase):
    def test_numeric_prefix_attr_is_quoted_in_nix_expressions(self):
        attr = "legacyPackages.x86_64-linux.opendeck-plugins.4ndv.akp03"
        pkg = (
            '(builtins.getFlake (toString ./.))."legacyPackages"."x86_64-linux"'
            '."opendeck-plugins"."4ndv"."akp03"'
        )
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "result.json"
            edits_file = output.with_suffix(".edits.json")
            edits_file.write_text("[]")
            with (
                patch.object(
                    package_updates,
                    "run",
                    side_effect=[
                        subprocess.CompletedProcess([], 0, stdout="true"),
                        subprocess.CompletedProcess([], 0, stdout="/nix/store/hook"),
                    ],
                ) as run,
                patch.object(
                    package_updates, "logged_build", return_value=(0, "")
                ) as logged_build,
            ):
                self.assertEqual(
                    package_updates.update_platform_deps({"attr": attr}, output), []
                )
            self.assertEqual(
                run.call_args_list[0].args[-1],
                f"let pkg = {pkg}; in pkg ? updatePlatformDeps",
            )
            self.assertEqual(
                run.call_args_list[1].args[-1], f"{pkg}.updatePlatformDeps"
            )
            logged_build.assert_called_once_with(
                "/nix/store/hook", attr, str(edits_file)
            )

    def test_actual_hook_failure_captures_traceback(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "missing" / "result.json"
            with (
                patch.object(
                    package_updates,
                    "run",
                    side_effect=[
                        subprocess.CompletedProcess([], 0, stdout="true"),
                        subprocess.CompletedProcess([], 0, stdout="/nix/store/hook"),
                    ],
                ),
                patch.object(
                    package_updates,
                    "logged_build",
                    return_value=(1, "FileNotFoundError: result.edits.json"),
                ),
            ):
                with self.assertRaises(subprocess.CalledProcessError) as caught:
                    package_updates.update_platform_deps(
                        {"attr": "packages.x86_64-linux.opendeck"}, output
                    )
            self.assertIn("FileNotFoundError", caught.exception.stdout)
            self.assertTrue(output.parent.is_dir())


class GeminiRetryTests(unittest.TestCase):
    def error(self, code, headers=None):
        return HTTPError(
            "https://example.invalid",
            code,
            "error",
            headers or {},
            io.BytesIO(b"untrusted error body"),
        )

    def test_503_retries_and_then_succeeds(self):
        response = io.BytesIO(
            json.dumps(
                {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": "review"}]},
                        }
                    ]
                }
            ).encode()
        )
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "secret"}),
            patch.object(
                audit,
                "urlopen",
                side_effect=[self.error(503, {"Retry-After": "25"}), response],
            ) as request,
            patch.object(audit.time, "sleep") as sleep,
            patch.object(audit.random, "uniform", return_value=0),
        ):
            self.assertEqual(audit.ask_gemini("prompt"), "review")
            sleep.assert_called_once_with(25)
            self.assertEqual(request.call_count, 2)
            self.assertNotIn("X-goog-api-key", request.call_args.args[0].headers)

    def test_503_exhausts_but_auth_failure_is_not_retried(self):
        for code, calls, error in (
            (503, 3, audit.TransientGeminiError),
            (401, 1, RuntimeError),
        ):
            with self.subTest(code=code):
                with (
                    patch.dict(os.environ, {"GEMINI_API_KEY": "secret"}),
                    patch.object(
                        audit,
                        "urlopen",
                        side_effect=[self.error(code) for _ in range(calls)],
                    ) as request,
                    patch.object(audit.time, "sleep"),
                ):
                    with self.assertRaisesRegex(error, f"HTTP {code}"):
                        audit.ask_gemini("prompt")
                    self.assertEqual(request.call_count, calls)

    def test_long_retry_after_is_not_ignored(self):
        with (
            patch.dict(os.environ, {"GEMINI_API_KEY": "secret"}),
            patch.object(
                audit, "urlopen", side_effect=self.error(429, {"Retry-After": "600"})
            ) as request,
            patch.object(audit.time, "sleep") as sleep,
        ):
            with self.assertRaises(audit.TransientGeminiError):
                audit.ask_gemini("prompt")
            request.assert_called_once()
            sleep.assert_not_called()


if __name__ == "__main__":
    unittest.main()
