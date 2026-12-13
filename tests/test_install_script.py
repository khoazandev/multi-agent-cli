import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SH = REPO_ROOT / "install.sh"
AGY_INSTALLER_URL = "https://antigravity.google/cli/install.sh"


class InstallScriptSecurityTests(unittest.TestCase):
    def test_no_silent_pipe_to_shell_and_prompts_with_url(self):
        script = INSTALL_SH.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"curl[^\n|]*\|\s*(ba)?sh\b", script),
            "install.sh must not pipe curl directly into sh/bash",
        )
        self.assertIn(AGY_INSTALLER_URL, script)
        self.assertIn("--yes", script)
        self.assertIn("External installer URL:", script)
        self.assertIn("Refusing to run external installer in non-interactive mode without --yes.", script)

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "requires POSIX bash")
    def test_help_and_unknown_option(self):
        help_res = subprocess.run(["bash", str(INSTALL_SH), "--help"], capture_output=True, text=True, timeout=15)
        self.assertEqual(help_res.returncode, 0, help_res.stderr)
        self.assertIn("--yes", help_res.stdout)

        bad_res = subprocess.run(["bash", str(INSTALL_SH), "--not-a-flag"], capture_output=True, text=True, timeout=15)
        self.assertEqual(bad_res.returncode, 2)

    @unittest.skipUnless(
        os.name == "posix" and os.uname().sysname == "Linux" and os.uname().machine == "x86_64" and shutil.which("bash"),
        "requires x86_64 Linux bash",
    )
    def test_external_installer_requires_confirmation_or_yes_flag(self):
        with tempfile.TemporaryDirectory(prefix="mac-install-test-") as tmp:
            root = Path(tmp)
            home = root / "home"
            fake_bin = root / "fake-bin"
            home.mkdir()
            fake_bin.mkdir()

            herdr_sha = re.search(r"herdr_sha='([0-9a-f]{64})'", INSTALL_SH.read_text(encoding="utf-8")).group(1)
            lib_dir = home / ".local" / "lib" / "multi-agent-cli"
            lib_dir.mkdir(parents=True)
            fake_herdr = lib_dir / "herdr"
            fake_herdr.write_text("#!/bin/sh\necho 'herdr 0.9.5'\n", encoding="utf-8")
            fake_herdr.chmod(0o755)

            curl_log = root / "curl.log"
            agy_ran = root / "agy-ran.flag"

            def write_exe(name, body):
                path = fake_bin / name
                path.write_text(body, encoding="utf-8")
                path.chmod(0o755)

            write_exe(
                "sha256sum",
                f"#!/bin/sh\n"
                f"if [ \"$1\" = '--check' ]; then\n"
                f"  read -r expected file\n"
                f"  [ \"$expected\" = '{herdr_sha}' ] && [ -r \"$file\" ] && exit 0\n"
                f"fi\n"
                f"exit 1\n",
            )
            write_exe(
                "go",
                "#!/bin/sh\n"
                "if [ \"$1\" = 'version' ]; then echo 'go version go1.26.8 linux/amd64'; exit 0; fi\n"
                "while [ $# -gt 0 ]; do\n"
                "  if [ \"$1\" = '-o' ]; then out=$2; shift 2; else shift; fi\n"
                "done\n"
                "printf '#!/bin/sh\\necho agys 0.2.40\\n' > \"$out\"\n"
                "chmod 0755 \"$out\"\n",
            )
            write_exe(
                "curl",
                f"#!/bin/sh\n"
                f"out=''\n"
                f"url=''\n"
                f"while [ $# -gt 0 ]; do\n"
                f"  case \"$1\" in\n"
                f"    -o) out=$2; shift 2 ;;\n"
                f"    https://*) url=$1; shift ;;\n"
                f"    *) shift ;;\n"
                f"  esac\n"
                f"done\n"
                f"printf '%s\\n' \"$url\" >> '{curl_log}'\n"
                f"cat <<'EOF' > \"$out\"\n"
                f"#!/bin/sh\n"
                f"touch '{agy_ran}'\n"
                f"mkdir -p \"$HOME/.local/bin\"\n"
                f"printf '#!/bin/sh\\necho agy 1.0.0\\n' > \"$HOME/.local/bin/agy\"\n"
                f"chmod 0755 \"$HOME/.local/bin/agy\"\n"
                f"EOF\n",
            )
            for tool in ("git", "python3", "tar"):
                real = shutil.which(tool)
                if real:
                    (fake_bin / tool).symlink_to(real)
                else:
                    write_exe(tool, "#!/bin/sh\nexit 0\n")

            env = {
                "HOME": str(home),
                "PATH": f"{fake_bin}:/usr/bin:/bin",
                "TERM": "dumb",
            }

            denied = subprocess.run(
                ["bash", str(INSTALL_SH)],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn(AGY_INSTALLER_URL, denied.stdout + denied.stderr)
            self.assertIn("--yes", denied.stderr)
            self.assertFalse(curl_log.exists(), "must not download external installer before confirmation")
            self.assertFalse(agy_ran.exists(), "must not execute external installer without confirmation")

            approved = subprocess.run(
                ["bash", str(INSTALL_SH), "--yes"],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(approved.returncode, 0, approved.stdout + approved.stderr)
            self.assertIn(AGY_INSTALLER_URL, approved.stdout)
            self.assertTrue(agy_ran.exists())
            self.assertIn(AGY_INSTALLER_URL, curl_log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
