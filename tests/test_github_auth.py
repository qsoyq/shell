import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "zshrc" / "github.zshrc"
TOKEN = "test-only-saved-credential"


class GithubAuthTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="github-auth-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "calls"
        self.pids = self.root / "pids"
        self.zsh = shutil.which("zsh")
        self.assertIsNotNone(self.zsh)
        for executable in ("env", "perl"):
            resolved = shutil.which(executable)
            self.assertIsNotNone(resolved)
            (self.bin / executable).symlink_to(resolved)
        self.write_executable(
            "gh",
            """#!/bin/sh
printf 'gh %s\n' "$*" >> "$TEST_CALLS"
printf '%s\n' "$$" >> "$TEST_PIDS"
if [ "${GH_TOKEN+x}" = x ] || [ "${GITHUB_TOKEN+x}" = x ] || [ "${GH_DEBUG+x}" = x ]; then
    exit 90
fi
security find-generic-password
""",
        )
        self.write_executable(
            "security",
            """#!/bin/sh
printf 'security %s\n' "$*" >> "$TEST_CALLS"
printf '%s\n' "$$" >> "$TEST_PIDS"
case "$TEST_MODE" in
    success) printf '%s\n' "$TEST_TOKEN" ;;
    failure) printf '%s\n' "$TEST_TOKEN"; printf '%s\n' "$TEST_TOKEN" >&2; exit 7 ;;
    empty) exit 0 ;;
    hang) printf '%s\n' "$TEST_TOKEN"; trap '' TERM; exec /bin/sleep 30 ;;
esac
""",
        )
        self.environment = {
            "PATH": str(self.bin),
            "HOME": str(self.home),
            "ZDOTDIR": str(self.home),
            "GH_CONFIG_DIR": str(self.home / "gh"),
            "XDG_CONFIG_HOME": str(self.home / "config"),
            "TEST_SOURCE": str(SOURCE),
            "TEST_CALLS": str(self.calls),
            "TEST_PIDS": str(self.pids),
            "TEST_TOKEN": TOKEN,
            "TEST_MODE": "success",
            "GH_TOKEN": "inherited-gh-token",
            "GITHUB_TOKEN": "inherited-github-token",
            "GH_DEBUG": "api",
        }
        self.addCleanup(self.kill_remaining_processes)

    def write_executable(self, name, contents):
        executable = self.bin / name
        executable.write_text(contents)
        executable.chmod(0o700)

    def kill_remaining_processes(self):
        if self.pids.exists():
            for value in self.pids.read_text().splitlines():
                try:
                    os.kill(int(value), signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def run_zsh(self, script, mode="success", flags=("-f",), source=True):
        self.environment["TEST_MODE"] = mode
        if source:
            script = f'source "$TEST_SOURCE"\n{script}'
        started = time.monotonic()
        home_entries = set(self.home.rglob("*"))
        result = subprocess.run(
            [self.zsh, *flags, "-c", script],
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=7,
        )
        self.elapsed = time.monotonic() - started
        self.assertNotIn(TOKEN, result.stdout + result.stderr)
        self.assertEqual(set(self.home.rglob("*")), home_entries)
        self.assertFalse((self.home / "gh").exists())
        self.assertFalse((self.home / "config").exists())
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def assert_one_read(self):
        self.assertEqual(
            self.calls.read_text().splitlines(),
            ["gh auth token --hostname github.com", "security find-generic-password"],
        )

    def assert_processes_stopped(self):
        deadline = time.monotonic() + 1
        remaining = set(self.pids.read_text().splitlines())
        while remaining and time.monotonic() < deadline:
            for value in tuple(remaining):
                try:
                    os.kill(int(value), 0)
                except ProcessLookupError:
                    remaining.remove(value)
            if remaining:
                time.sleep(0.01)
        self.assertFalse(remaining, f"Credential processes still alive: {remaining}")

    def test_shell_startup_does_not_read_credentials(self):
        (self.home / ".zshenv").write_text('source "$TEST_SOURCE"\n')
        (self.home / ".zshrc").write_text('source "$TEST_SOURCE"\n')
        for flags in (("-d",), ("-d", "-i"), ("-d", "-l"), ("-d", "-i", "-l")):
            for inherited in (True, False):
                with self.subTest(flags=flags, inherited=inherited):
                    if inherited:
                        self.environment.update(GH_TOKEN="inherited-gh-token", GITHUB_TOKEN="inherited-github-token")
                    else:
                        self.environment.pop("GH_TOKEN", None)
                        self.environment.pop("GITHUB_TOKEN", None)
                    self.calls.unlink(missing_ok=True)
                    result = self.run_zsh("print -r -- started", flags=flags, source=False)
                    self.assertEqual(result.stdout, "started\n")
                    self.assertFalse(self.calls.exists(), "Startup read credentials")

    def test_refresh_exports_saved_token_and_removes_override(self):
        result = self.run_zsh("""
github_auth_refresh || exit 10
[[ -z ${GH_TOKEN+x} && $GITHUB_TOKEN == $TEST_TOKEN ]] || exit 11
[[ ${parameters[GITHUB_TOKEN]} == *export* && $GH_DEBUG == api ]] || exit 12
""")
        self.assertEqual(result.stdout + result.stderr, "")
        self.assert_one_read()

    def test_refresh_failure_preserves_environment(self):
        for mode in ("failure", "empty", "hang"):
            with self.subTest(mode=mode):
                self.calls.unlink(missing_ok=True)
                result = self.run_zsh(
                    """
github_auth_refresh && exit 10
[[ $GH_TOKEN == inherited-gh-token && $GITHUB_TOKEN == inherited-github-token ]] || exit 11
[[ $GH_DEBUG == api ]] || exit 12
""",
                    mode=mode,
                )
                self.assertIn("environment unchanged", result.stderr)
                self.assert_one_read()
                if mode == "hang":
                    self.assertLess(self.elapsed, 5)
                    self.assert_processes_stopped()

    def test_failed_refresh_leaves_unset_tokens_unset(self):
        self.environment.pop("GH_TOKEN")
        self.environment.pop("GITHUB_TOKEN")
        self.run_zsh(
            """
github_auth_refresh && exit 10
[[ -z ${GH_TOKEN+x} && -z ${GITHUB_TOKEN+x} ]] || exit 11
""",
            mode="failure",
        )

    def test_readonly_tokens_fail_without_changing_environment(self):
        for variable in ("GH_TOKEN", "GITHUB_TOKEN"):
            with self.subTest(variable=variable):
                self.calls.unlink(missing_ok=True)
                self.run_zsh(f"""
readonly {variable}
github_auth_refresh && exit 10
[[ $GH_TOKEN == inherited-gh-token && $GITHUB_TOKEN == inherited-github-token ]] || exit 11
""")
                self.assertFalse(self.calls.exists())

    def test_refresh_does_not_trace_token_and_restores_options(self):
        self.run_zsh("""
set -x
github_auth_refresh || exit 10
[[ -o xtrace ]] || exit 11
set +x
[[ $GITHUB_TOKEN == $TEST_TOKEN ]] || exit 12
""")

    def test_with_token_is_scoped_to_child(self):
        self.run_zsh(
            """
with_gh_token "$ZSH_BIN" -f -c '[[ -z ${GH_TOKEN+x} && $GITHUB_TOKEN == $TEST_TOKEN && $1 == "argument with spaces" ]]' -- 'argument with spaces' || exit 10
[[ $GH_TOKEN == inherited-gh-token && $GITHUB_TOKEN == inherited-github-token ]] || exit 11
""".replace("$ZSH_BIN", self.zsh)
        )
        self.assert_one_read()

    def test_with_token_failure_never_runs_command(self):
        for mode in ("failure", "empty", "hang"):
            with self.subTest(mode=mode):
                result = self.run_zsh(
                    """
with_gh_token print should-not-run && exit 10
[[ $GH_TOKEN == inherited-gh-token && $GITHUB_TOKEN == inherited-github-token ]] || exit 11
""",
                    mode=mode,
                )
                self.assertEqual(result.stdout, "")
                if mode == "hang":
                    self.assertLess(self.elapsed, 5)
                    self.assert_processes_stopped()

    def test_with_token_preserves_command_exit_status(self):
        self.run_zsh(
            """
with_gh_token "$ZSH_BIN" -f -c 'exit 42'
[[ $? == 42 ]] || exit 10
""".replace("$ZSH_BIN", self.zsh)
        )

    def test_with_token_requires_a_command_before_reading_credentials(self):
        result = self.run_zsh("with_gh_token; [[ $? == 2 ]]")
        self.assertIn("Usage:", result.stderr)
        self.assertFalse(self.calls.exists())

    def test_missing_timeout_dependency_fails_closed(self):
        (self.bin / "perl").unlink()
        self.run_zsh("""
github_auth_refresh && exit 10
[[ $GH_TOKEN == inherited-gh-token && $GITHUB_TOKEN == inherited-github-token ]] || exit 11
""")
        self.assertFalse(self.calls.exists())

    def test_missing_gh_preserves_environment(self):
        (self.bin / "gh").unlink()
        self.run_zsh("""
github_auth_refresh && exit 10
[[ $GH_TOKEN == inherited-gh-token && $GITHUB_TOKEN == inherited-github-token ]] || exit 11
""")
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
