import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


scripts = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(scripts))
spec = importlib.util.spec_from_file_location("workbench", scripts / "agy-herdr-projects.py")
workbench = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = workbench
spec.loader.exec_module(workbench)


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.state = self.root / "state"
        self.state.mkdir()
        self.profiles = self.root / "custom-profiles-root"
        self.stack = [
            patch.object(workbench, "linux_home", self.root),
            patch.object(workbench, "state_dir", self.state),
            patch.object(workbench, "shared_skills", self.root / "skills"),
        ]
        for setting in self.stack:
            setting.start()
            self.addCleanup(setting.stop)

    def test_explicit_fresh_count_and_legacy_migration(self):
        self.assertEqual(len(workbench.load_projects(2)), 2)
        (self.state / "project-count").write_text("6\n")
        self.assertEqual(len(workbench.load_projects(2)), 6)
        (self.state / "project-count").write_text("corrupt\n")
        self.assertEqual(len(workbench.load_projects(1)), 1)

    def test_pane_ids_survive_cwd_changes_and_ignore_scratch_pane(self):
        project = workbench.project_for(1)
        managed = {"pane_id": "w1:p1", "terminal_id": "term-original",
                   "label": project.pane_label, "cwd": str(project.repo / "sub")}
        scratch = {"pane_id": "w1:p2", "terminal_id": "term-scratch", "cwd": str(project.repo)}
        result = workbench.match_panes([project], [scratch, managed], {})
        self.assertEqual(result[project.id]["pane_id"], "w1:p1")
        managed["label"] = "Renamed"
        result = workbench.match_panes([project], [scratch, managed], {project.id: "term-original"})
        self.assertEqual(result[project.id]["pane_id"], "w1:p1")

    def test_existing_skill_manifest_keeps_user_content(self):
        project = workbench.project_for(1)
        manifest = self.profiles / "profiles" / project.profile / ".gemini" / "config" / "skills.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('{"entries":[{"path":"/user/skills"}],"exclude":["old"]}')
        workbench.prepare_projects([project], self.profiles)
        workbench.prepare_projects([project], self.profiles)
        result = json.loads(manifest.read_text())
        self.assertEqual(result["exclude"], ["old"])
        self.assertEqual(result["entries"], [{"path": "/user/skills"}, {"path": str(self.root / "skills")}])

    def test_two_projects_share_account_name_with_distinct_profile_storage(self):
        first = workbench.project_for(1)
        second = workbench.Project("other", "Other project", self.root / "another", (first.profile,))
        second = workbench.assign_account_slots(second, [first])
        workbench.validate_projects([first, second])
        workbench.save_projects([first, second])
        first, second = workbench.load_projects()
        self.assertEqual(first.profile, second.profile)
        self.assertEqual(first.runtime_profile(first.profile), first.profile)
        self.assertNotEqual(first.runtime_profile(first.profile), second.runtime_profile(second.profile))
        workbench.prepare_projects([first, second], self.profiles)
        self.assertTrue((self.profiles / "profiles" / second.runtime_profile(second.profile)).is_dir())

    def test_reuse_copies_only_login_and_never_replaces_existing_credentials(self):
        source = workbench.project_for(1)
        target = workbench.assign_account_slots(
            workbench.Project("other", "Second repo", self.root / "other", (source.profile,)), [source])
        profiles = self.profiles / "profiles"
        source_path = profiles / source.profile / workbench.credential_paths[0]
        source_path.parent.mkdir(parents=True)
        source_path.write_text('{"token":{"refresh_token":"fixture-value"}}')
        (source_path.parent / "history.jsonl").write_text("fixture history")
        destination = profiles / target.runtime_profile(source.profile) / workbench.credential_paths[0]
        self.assertTrue(workbench.reuse_account_login(target, source.profile, [source, target], self.profiles))
        self.assertEqual(json.loads(destination.read_text()), json.loads(source_path.read_text()))
        self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
        self.assertFalse((destination.parent / "history.jsonl").exists())
        destination.write_text('{"token":{"refresh_token":"own-login"}}')
        self.assertFalse(workbench.reuse_account_login(target, source.profile, [source, target], self.profiles))
        self.assertIn("own-login", destination.read_text())

    def test_list_project_conversations_filters_by_repo_and_extracts_title(self):
        project = workbench.project_for(1)
        project.repo.mkdir(parents=True)
        other_repo = self.root / "other-repo"
        other_repo.mkdir()
        app_dir = self.profiles / "profiles" / project.profile / ".gemini" / "antigravity-cli"
        app_dir.mkdir(parents=True)
        for cid in ("conv-old", "conv-new", "conv-other"):
            transcript = app_dir / "brain" / cid / ".system_generated" / "logs" / "transcript.jsonl"
            transcript.parent.mkdir(parents=True)
            transcript.write_text('{"type":"USER_INPUT","content":"<USER_REQUEST>\\nFix login flow\\n</USER_REQUEST>"}\n')
        (app_dir / "history.jsonl").write_text(
            json.dumps({"conversationId": "conv-old", "workspace": str(project.repo), "display": "Initial chat", "timestamp": 1000}) + "\n"
            + json.dumps({"conversationId": "conv-new", "workspace": str(project.repo), "display": "", "timestamp": 2000}) + "\n"
            + json.dumps({"conversationId": "conv-other", "workspace": str(other_repo), "display": "Other repo", "timestamp": 3000}) + "\n"
        )
        pointer = workbench.session_file(project, project.profile)
        pointer.parent.mkdir(parents=True)
        pointer.write_text("conv-old\n")

        sessions = workbench.list_project_conversations(project, project.profile, self.profiles)
        self.assertEqual([item["id"] for item in sessions], ["conv-new", "conv-old"])
        self.assertEqual(sessions[0]["title"], "Fix login flow")
        self.assertFalse(sessions[0]["current"])
        self.assertEqual(sessions[1]["title"], "Initial chat")
        self.assertTrue(sessions[1]["current"])

    def test_reuse_updates_seeded_slot_after_relogin_while_keeping_own_login(self):
        source = workbench.project_for(1)
        target = workbench.assign_account_slots(
            workbench.Project("other", "Second repo", self.root / "other", (source.profile,)), [source])
        profiles = self.profiles / "profiles"
        source_path = profiles / source.profile / workbench.credential_paths[0]
        source_path.parent.mkdir(parents=True)
        source_path.write_text('{"token":{"refresh_token":"old-token"}}')
        destination = profiles / target.runtime_profile(source.profile) / workbench.credential_paths[0]

        self.assertTrue(workbench.reuse_account_login(target, source.profile, [source, target], self.profiles))
        os.utime(destination, (1000, 1000))
        source_path.write_text('{"token":{"refresh_token":"new-token"}}')
        os.utime(source_path, (2000, 2000))

        self.assertTrue(workbench.reuse_account_login(target, source.profile, [source, target], self.profiles))
        self.assertEqual(json.loads(destination.read_text())["token"]["refresh_token"], "new-token")

        destination.write_text('{"token":{"refresh_token":"own-login"}}')
        source_path.write_text('{"token":{"refresh_token":"third-token"}}')
        os.utime(source_path, (3000, 3000))
        self.assertFalse(workbench.reuse_account_login(target, source.profile, [source, target], self.profiles))
        self.assertIn("own-login", destination.read_text())

    def test_proc_client_detection_and_strict_resumable_workspace(self):
        proc_root = self.root / "proc"
        uid = os.getuid()
        target_socket = b"HERDR_SOCKET_PATH=/run/test/h.sock"

        def add_proc(pid, cmdline, environ):
            entry = proc_root / pid
            entry.mkdir(parents=True)
            (entry / "cmdline").write_bytes(b"\0".join(cmdline) + b"\0")
            (entry / "environ").write_bytes(b"\0".join(environ) + b"\0")

        with patch.object(workbench.os, "getuid", return_value=uid):
            add_proc("100", [b"/opt/bin/herdr", b"server"], [target_socket])
            add_proc("101", [b"/opt/bin/herdr", b"--session", b"other"], [b"HERDR_SOCKET_PATH=/run/other/h.sock"])
            add_proc("102", [b"/opt/bin/herdr", b"status", b"client"], [target_socket])
            self.assertFalse(workbench._has_herdr_client_process(target_socket, proc_root=proc_root))
            add_proc("103", [b"/home/agycli/.local/lib/multi-agent-cli/herdr"], [b"FOO=1", target_socket])
            self.assertTrue(workbench._has_herdr_client_process(target_socket, proc_root=proc_root))

        project = workbench.project_for(1)
        project.repo.mkdir(parents=True)
        other_repo = self.root / "other-repo"
        other_repo.mkdir()
        app_dir = self.profiles / "profiles" / project.profile / ".gemini" / "antigravity-cli"
        for cid in ("conv-empty", "conv-other", "conv-match"):
            (app_dir / "brain" / cid).mkdir(parents=True)
        (app_dir / "history.jsonl").write_text(
            json.dumps({"conversationId": "conv-empty", "workspace": "", "display": "Empty"}) + "\n"
            + json.dumps({"conversationId": "conv-other", "workspace": str(other_repo), "display": "Other"}) + "\n"
            + json.dumps({"conversationId": "conv-match", "workspace": str(project.repo), "display": "Match"}) + "\n"
        )
        self.assertFalse(workbench.has_resumable_conversation(self.profiles, project.profile, "conv-empty", project.repo))
        self.assertFalse(workbench.has_resumable_conversation(self.profiles, project.profile, "conv-other", project.repo))
        self.assertTrue(workbench.has_resumable_conversation(self.profiles, project.profile, "conv-match", project.repo))

    def test_conversation_history_handles_malformed_jsonl_and_skips_unneeded_transcript_reads(self):
        project = workbench.project_for(1)
        project.repo.mkdir(parents=True)
        app_dir = self.profiles / "profiles" / project.profile / ".gemini" / "antigravity-cli"
        transcript = app_dir / "brain" / "conv-good" / ".system_generated" / "logs" / "transcript.jsonl"
        transcript.parent.mkdir(parents=True)
        transcript.write_text('null\n{"type":"USER_INPUT","content":"Fallback title"}\n')
        (app_dir / "history.jsonl").write_text(
            '{"conversationId": "conv-good", broken json\n'
            + '["conv-good"]\n'
            + json.dumps({"conversationId": "conv-good", "workspace": 123, "display": "Bad workspace"}) + "\n"
            + json.dumps({"conversationId": "conv-good", "workspace": str(project.repo), "display": "Existing title", "timestamp": 5000}) + "\n"
        )
        self.assertTrue(workbench.has_resumable_conversation(self.profiles, project.profile, "conv-good", project.repo))
        with patch.object(workbench, "transcript_title", wraps=workbench.transcript_title) as title_spy:
            sessions = workbench.list_project_conversations(project, project.profile, self.profiles)
            title_spy.assert_not_called()
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]["title"], "Existing title")

    def test_open_conversation_preserves_pointer_when_running_pane_not_closed(self):
        project = workbench.project_for(1)
        project.repo.mkdir(parents=True)
        app_dir = self.profiles / "profiles" / project.profile / ".gemini" / "antigravity-cli"
        (app_dir / "brain" / "conv-new").mkdir(parents=True)
        (app_dir / "history.jsonl").write_text(
            json.dumps({"conversationId": "conv-new", "workspace": str(project.repo), "display": "New", "timestamp": 5000}) + "\n"
        )
        pointer = workbench.session_file(project, project.profile)
        pointer.parent.mkdir(parents=True)
        pointer.write_text("conv-old\n")

        def fake_herdr(_env, *args, **_kwargs):
            if args[:2] == ("status", "server"):
                return {"running": True}
            return {"panes": [{"pane_id": "p1", "terminal_id": "t1", "label": project.pane_label}]}

        with patch.object(workbench, "load_projects", return_value=[project]), \
                patch.object(workbench, "accounts_root", return_value=self.profiles), \
                patch.object(workbench, "legacy_running", return_value=False), \
                patch.object(workbench, "server_environment", return_value={"HERDR_SOCKET_PATH": "/tmp/s"}), \
                patch.object(workbench, "herdr", side_effect=fake_herdr), \
                patch.object(workbench, "find_workspace", return_value="ws1"), \
                patch.object(workbench, "save_projects"), \
                patch.object(sys, "argv", ["agy-herdr-projects", "--open", project.id, "--conversation", "conv-new", "--prepare"]):
            with self.assertRaisesRegex(ValueError, "Close the pane"):
                workbench.main()
        self.assertEqual(pointer.read_text().strip(), "conv-old")

    def test_always_accept_is_opt_in_by_flag_or_env(self):
        project = workbench.project_for(1)
        project.repo.mkdir(parents=True)
        pointer = workbench.session_file(project, project.profile)
        pointer.parent.mkdir(parents=True)
        pointer.write_text("conv-1\n")

        self.assertFalse(workbench.allow_skip_permissions({}))
        self.assertTrue(workbench.allow_skip_permissions({"MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS": "1"}))
        self.assertFalse(workbench.allow_skip_permissions({
            "MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS": "1",
            "MULTI_AGENT_CLI_ASK_PERMISSIONS": "1",
        }))

        default_cmd = workbench.pane_command(project, fresh=False)
        self.assertNotIn("--dangerously-skip-permissions", default_cmd)
        self.assertIn("--conversation=conv-1", default_cmd)

        opt_in_cmd = workbench.pane_command(project, fresh=False, dangerously_skip_permissions=True)
        self.assertEqual(opt_in_cmd[-3:], ["--", "--conversation=conv-1", "--dangerously-skip-permissions"])

        opt_in_fresh_cmd = workbench.pane_command(project, fresh=True, dangerously_skip_permissions=True)
        self.assertEqual(opt_in_fresh_cmd[-2:], ["--", "--dangerously-skip-permissions"])

        captured_envs = []

        def fake_execve(_exe, _argv, env):
            captured_envs.append(dict(env))
            raise SystemExit(0)

        with patch.object(workbench, "load_projects", return_value=[project]), \
                patch.object(workbench, "accounts_root", return_value=self.profiles), \
                patch.object(workbench, "legacy_running", return_value=False), \
                patch.object(workbench, "shared_directory_args", return_value=[]), \
                patch.object(workbench.os, "chdir"), \
                patch.object(workbench.os, "set_inheritable"), \
                patch.object(workbench.os, "execve", side_effect=fake_execve):
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(SystemExit):
                    workbench.run_profile(project.profile, [])
            with patch.dict(os.environ, {"MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS": "1"}, clear=True):
                with self.assertRaises(SystemExit):
                    workbench.run_profile(project.profile, [])
            with patch.dict(
                os.environ,
                {"MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS": "1", "MULTI_AGENT_CLI_ASK_PERMISSIONS": "1"},
                clear=True,
            ):
                with self.assertRaises(SystemExit):
                    workbench.run_profile(project.profile, [])

        self.assertEqual(captured_envs[0].get("MULTI_AGENT_CLI_ASK_PERMISSIONS"), "1")
        self.assertNotIn("MULTI_AGENT_CLI_ASK_PERMISSIONS", captured_envs[1])
        self.assertEqual(captured_envs[1].get("MULTI_AGENT_CLI_DANGEROUSLY_SKIP_PERMISSIONS"), "1")
        self.assertEqual(captured_envs[2].get("MULTI_AGENT_CLI_ASK_PERMISSIONS"), "1")

    def test_profile_and_credential_permissions_enforced_0700_and_0600(self):
        source = workbench.project_for(1)
        target = workbench.assign_account_slots(
            workbench.Project("other", "Second repo", self.root / "other", (source.profile,)), [source]
        )
        profiles_dir = self.profiles / "profiles"
        source_profile = profiles_dir / source.profile
        source_cred = source_profile / workbench.credential_paths[0]
        source_cred.parent.mkdir(parents=True)
        source_cred.write_text('{"token":{"refresh_token":"fixture-value"}}')
        manifest = source_profile / ".gemini" / "config" / "skills.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('{"entries":[]}')

        if os.name == "posix":
            for loose_dir in (self.profiles, profiles_dir, source_profile, source_profile / ".gemini",
                              source_cred.parent, manifest.parent, self.state):
                os.chmod(loose_dir, 0o755)
            os.chmod(source_cred, 0o644)
            os.chmod(manifest, 0o644)

        chmod_calls = []
        real_chmod = os.chmod

        def tracking_chmod(path, mode, *args, **kwargs):
            chmod_calls.append((Path(path), mode))
            return real_chmod(path, mode, *args, **kwargs)

        with patch.object(workbench.os, "chmod", side_effect=tracking_chmod):
            workbench.prepare_projects([source, target], self.profiles)
            self.assertTrue(workbench.reuse_account_login(target, source.profile, [source, target], self.profiles))

        target_profile = profiles_dir.resolve() / target.runtime_profile(source.profile)
        target_cred = target_profile / workbench.credential_paths[0]
        seeded_marker = target_profile / ".workbench-seeded-token"

        recorded_modes = {path.resolve(): mode for path, mode in chmod_calls}
        for private_dir in (
            self.profiles,
            profiles_dir,
            source_profile,
            source_profile / ".gemini",
            source_cred.parent,
            manifest.parent,
            target_profile,
            target_profile / ".gemini",
            target_cred.parent,
        ):
            self.assertEqual(recorded_modes.get(private_dir.resolve()), 0o700, f"missing 0700 on {private_dir}")
        self.assertEqual(recorded_modes.get(source_cred.resolve()), 0o600)

        if os.name == "posix":
            for private_dir in (
                self.profiles,
                profiles_dir,
                source_profile,
                source_profile / ".gemini",
                source_cred.parent,
                manifest.parent,
                target_profile,
                target_profile / ".gemini",
                target_cred.parent,
            ):
                self.assertEqual(private_dir.stat().st_mode & 0o777, 0o700, f"wrong mode on {private_dir}")
            for private_file in (source_cred, manifest, target_cred, seeded_marker):
                self.assertEqual(private_file.stat().st_mode & 0o777, 0o600, f"wrong mode on {private_file}")


if __name__ == "__main__":
    unittest.main()
