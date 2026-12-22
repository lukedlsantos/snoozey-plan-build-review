"""Tests for setup_agents.py. Every test uses its own temp HOME and config folder."""
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "snoozey-plan-build-review"
spec = importlib.util.spec_from_file_location("setup_agents", str(SKILL / "scripts" / "setup_agents.py"))
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def snapshot(folder):
    """Every path under folder, with its type, mode and content."""
    out = {}
    for path in sorted(Path(folder).rglob("*")):
        key = str(path.relative_to(folder))
        if path.is_symlink():
            out[key] = ("link", os.readlink(str(path)))
        elif path.is_dir():
            out[key] = ("dir",)
        else:
            out[key] = ("file", stat.S_IMODE(path.stat().st_mode), path.read_bytes())
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp))
        self.home = self.tmp / "home"
        self.config = self.home / "config"
        self.project = self.tmp / "work" / "app"
        self.config.mkdir(parents=True)
        self.project.mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), CLAUDE_CONFIG_DIR=str(self.config))
        patch = mock.patch.dict(os.environ, env, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.md = self.config / "CLAUDE.md"
        self.agent = self.config / "agents" / "snoozey-builder.md"

    def run_tool(self, *args, scope="user", code=0):
        extra = ["--project", str(self.project)] if scope == "project" else []
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            got = tool.main(list(args) + ["--scope", scope] + extra)
        text = out.getvalue() + err.getvalue()
        self.assertEqual(got, code, text)
        return text

    def assert_round_trip(self, scope="user"):
        before = snapshot(self.tmp)
        self.run_tool("install", scope=scope)
        self.assertNotEqual(before, snapshot(self.tmp))
        self.run_tool("uninstall", scope=scope)
        self.assertEqual(before, snapshot(self.tmp))


class Plan(Base):
    def test_plan_is_the_default_and_changes_nothing(self):
        self.md.write_text("mine\n")
        before = snapshot(self.tmp)
        text = self.run_tool()
        self.assertEqual(before, snapshot(self.tmp))
        self.assertIn("Dry run", text)
        self.assertIn("+model: sonnet", text)
        self.assertIn("+" + tool.START, text)

    def test_plan_shows_exactly_what_install_does(self):
        self.md.write_text("mine")
        shown = self.run_tool("plan").split("\nDry run.")[0]
        done = self.run_tool("install").split("\nInstalled.")[0]
        self.assertEqual(shown, done)

    def test_dry_run_flags_change_nothing(self):
        self.run_tool("install", "--dry-run")
        self.assertEqual({}, snapshot(self.config))
        self.run_tool("install")
        before = snapshot(self.tmp)
        self.run_tool("uninstall", "--dry-run")
        self.assertEqual(before, snapshot(self.tmp))

    def test_scope_must_be_chosen(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            tool.main(["install"])


class Install(Base):
    def test_installs_three_agents_and_one_block(self):
        self.run_tool("install")
        self.assertEqual({p.stem for p in (self.config / "agents").iterdir()}, set(tool.AGENTS))
        self.assertEqual(self.md.read_bytes(), tool.shipped_block())
        self.assertIn("installed", self.run_tool("status"))

    def test_running_twice_changes_nothing(self):
        self.md.write_text("mine\n")
        self.run_tool("install")
        before = snapshot(self.tmp)
        self.assertIn("Nothing to change", self.run_tool("install"))
        self.assertIn("Nothing to change", self.run_tool("plan"))
        self.assertEqual(before, snapshot(self.tmp))

    def test_backup_is_made_before_a_change(self):
        self.md.write_text("mine\n")
        self.run_tool("install")
        saved = list((self.config / tool.NAME / "backups").iterdir())
        self.assertEqual([p.read_text() for p in saved], ["mine\n"])

    def test_own_text_is_kept_byte_for_byte(self):
        text = "# Mine\r\n\r\nR\u00e8gles\r\n".encode("utf-8")
        self.md.write_bytes(text)
        self.run_tool("install")
        data = self.md.read_bytes()
        self.assertTrue(data.startswith(text))
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_file_mode_is_kept(self):
        self.md.write_text("mine\n")
        self.md.chmod(0o600)
        self.run_tool("install")
        self.assertEqual(stat.S_IMODE(self.md.stat().st_mode), 0o600)

    def test_settings_are_never_written(self):
        settings = self.config / "settings.json"
        settings.write_text('{"model": "sonnet"}')
        self.run_tool("install")
        self.assertEqual(settings.read_text(), '{"model": "sonnet"}')
        self.run_tool("uninstall")
        self.assertEqual(settings.read_text(), '{"model": "sonnet"}')

    def test_sonnet_reviewer_choice_is_remembered(self):
        self.run_tool("install", "--reviewer-model", "sonnet")
        reviewer = self.config / "agents" / "snoozey-reviewer.md"
        self.assertIn("\nmodel: sonnet\n", reviewer.read_text())
        self.run_tool("install")
        self.assertIn("\nmodel: sonnet\n", reviewer.read_text())
        self.run_tool("install", "--reviewer-model", "opus")
        self.assertIn("\nmodel: opus\n", reviewer.read_text())

    def test_update_replaces_only_our_untouched_files_and_block(self):
        self.md.write_text("top\n")
        self.run_tool("install")
        self.md.write_text(self.md.read_text() + "bottom\n")
        newer = self.tmp / "assets"
        shutil.copytree(str(SKILL / "assets"), str(newer))
        for path in (newer / "claude-md-block.md", newer / "agents" / "snoozey-builder.md"):
            path.write_text(path.read_text().replace("brief", "BRIEF"))
        with mock.patch.object(tool, "ASSETS", newer):
            self.run_tool("install")
            self.assertIn("BRIEF", self.agent.read_text())
            text = self.md.read_text()
            self.assertIn("BRIEF", text)
            self.assertTrue(text.startswith("top\n"))
            self.assertTrue(text.endswith("bottom\n"))
            self.run_tool("uninstall")
        self.assertEqual(self.md.read_text(), "top\nbottom\n")


class NeverOverwrite(Base):
    def test_existing_agent_file_stops_everything(self):
        self.agent.parent.mkdir()
        self.agent.write_text("my own agent")
        before = snapshot(self.tmp)
        self.assertIn("already exists", self.run_tool("install", code=2))
        self.assertEqual(before, snapshot(self.tmp))

    def test_same_agent_name_in_another_file_stops(self):
        other = self.config / "agents" / "team" / "mine.md"
        other.parent.mkdir(parents=True)
        other.write_text("---\ndescription: x\nname: snoozey-reviewer\n---\nhi\n")
        before = snapshot(self.tmp)
        self.assertIn("already uses the name", self.run_tool("install", code=2))
        self.assertEqual(before, snapshot(self.tmp))

    def test_edited_agent_is_kept_by_install_and_uninstall(self):
        self.run_tool("install")
        self.agent.write_text("edited")
        self.assertIn("Your version stays", self.run_tool("install", "--reviewer-model", "sonnet"))
        self.assertEqual(self.agent.read_text(), "edited")
        self.assertIn("edited since install", self.run_tool("status"))
        self.run_tool("uninstall")
        self.assertEqual(self.agent.read_text(), "edited")
        self.assertEqual([p.name for p in self.agent.parent.iterdir()], [self.agent.name])

    def test_edited_reviewer_keeps_its_model_in_the_record(self):
        self.run_tool("install")
        reviewer = self.config / "agents" / "snoozey-reviewer.md"
        reviewer.write_text(reviewer.read_text() + "my note\n")
        text = self.run_tool("install", "--reviewer-model", "sonnet")
        self.assertIn("stays on opus", text)
        self.assertIn("\nmodel: opus\n", reviewer.read_text())
        self.assertIn("Reviewer model at install: opus", self.run_tool("status"))

    def test_agent_name_after_a_bom_is_seen(self):
        other = self.config / "agents" / "mine.md"
        other.parent.mkdir()
        other.write_bytes(b"\xef\xbb\xbf---\nname: snoozey-builder\ndescription: x\n---\n")
        before = snapshot(self.tmp)
        self.assertIn("already uses the name", self.run_tool("install", code=2))
        self.assertEqual(before, snapshot(self.tmp))

    def test_identical_file_that_was_already_there_stays_after_uninstall(self):
        self.agent.parent.mkdir()
        self.agent.write_bytes(tool.shipped_agent("snoozey-builder", "opus"))
        self.assert_round_trip()

    def test_edited_block_is_kept_by_install_and_backed_up_by_uninstall(self):
        self.md.write_text("mine\n")
        self.run_tool("install")
        self.md.write_text(self.md.read_text().replace("Rules:", "My rules:"))
        self.assertIn("Your version stays", self.run_tool("install"))
        self.assertIn("My rules:", self.md.read_text())
        self.run_tool("uninstall")
        self.assertEqual(self.md.read_text(), "mine\n")
        saved = [p.read_text() for p in (self.config / tool.NAME / "backups").iterdir()]
        self.assertTrue(any("My rules:" in text for text in saved))

    def test_unknown_block_and_broken_markers_stop(self):
        for text in (tool.START + "\nother\n" + tool.END + "\n", tool.START + "\nno end\n",
                     tool.END + "\n" + tool.START + "\n",
                     (tool.START + "\n" + tool.END + "\n") * 2):
            with self.subTest(text=text):
                self.md.write_text(text)
                before = snapshot(self.tmp)
                self.run_tool("install", code=2)
                self.assertEqual(before, snapshot(self.tmp))

    def test_marker_mentioned_in_a_sentence_is_ignored(self):
        self.md.write_text("The line `%s` starts the block.\n" % tool.START)
        self.assert_round_trip()

    def test_file_that_is_not_utf8_stops(self):
        self.md.write_bytes("hello\n".encode("utf-16"))
        before = snapshot(self.tmp)
        self.run_tool("install", code=2)
        self.assertEqual(before, snapshot(self.tmp))


class Uninstall(Base):
    def test_restores_every_starting_point_exactly(self):
        for start in (None, b"", b"\n", b"mine", b"mine\n", b"mine\n\n\n", b"a\r\nb\r\n", b"a\r\nb",
                      b"\xef\xbb\xbfbom\n"):
            with self.subTest(start=start):
                if self.md.exists():
                    self.md.unlink()
                if start is not None:
                    self.md.write_bytes(start)
                self.assert_round_trip()

    def test_restores_when_config_folder_was_missing(self):
        self.config.rmdir()
        self.assert_round_trip()
        self.assertFalse(self.config.exists())

    def test_later_text_is_kept(self):
        self.md.write_text("top")
        self.run_tool("install")
        self.md.write_text("new first line\n" + self.md.read_text() + "new last line\n")
        text = self.run_tool("uninstall")
        self.assertEqual(self.md.read_text(), "new first line\ntop\nnew last line\n")
        self.assertIn("backups were kept", text)

    def test_file_we_created_stays_if_text_was_added(self):
        self.run_tool("install")
        self.md.write_text(self.md.read_text() + "mine now\n")
        self.run_tool("uninstall")
        self.assertEqual(self.md.read_text(), "mine now\n")

    def test_block_removed_by_hand(self):
        self.md.write_text("mine\n")
        self.run_tool("install")
        self.md.write_text("rewritten\n")
        self.run_tool("uninstall")
        self.assertEqual(self.md.read_text(), "rewritten\n")
        saved = [p.read_text() for p in (self.config / tool.NAME / "backups").iterdir()]
        self.assertIn("mine\n", saved)

    def test_nothing_installed_is_fine(self):
        self.md.write_text("mine\n")
        before = snapshot(self.tmp)
        self.assertIn("Nothing to remove", self.run_tool("uninstall"))
        self.run_tool("status")
        self.assertEqual(before, snapshot(self.tmp))

    def test_other_agents_and_files_stay(self):
        other = self.config / "agents" / "other.md"
        other.parent.mkdir()
        other.write_text("---\nname: other\ndescription: x\n---\n")
        self.assert_round_trip()

    def test_damaged_record_stops(self):
        self.run_tool("install")
        record = self.config / tool.NAME / "record.json"
        good = json.loads(record.read_text())
        bad_gap = dict(good, claude_md=dict(good["claude_md"], gap="mine"))
        for text in ("{", "[]", "{}", json.dumps(bad_gap)):
            record.write_text(text)
            before = snapshot(self.tmp)
            self.run_tool("uninstall", code=2)
            self.assertEqual(before, snapshot(self.tmp))


class Failure(Base):
    def test_failed_write_puts_everything_back(self):
        self.md.write_text("mine\n")
        real = tool.write_file
        for command in ("install", "uninstall"):
            before = snapshot(self.tmp)
            for fail_at in range(1, 8):
                calls = []

                def flaky(path, data):
                    calls.append(path)
                    if len(calls) == fail_at:
                        raise OSError("disk full")
                    real(path, data)

                with self.subTest(command=command, fail_at=fail_at), \
                        mock.patch.object(tool, "write_file", flaky):
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        code = tool.main([command, "--scope", "user"])
                    if code == 0:
                        break
                    self.assertEqual(before, snapshot(self.tmp))
            else:
                self.fail("never got through")
            self.assertGreater(fail_at, 1)


@unittest.skipIf(os.name == "nt" or os.geteuid() == 0, "needs POSIX folder rights, not root")
class ReadOnly(Base):
    def setUp(self):
        super().setUp()
        self.locked = self.tmp / "locked"
        self.locked.mkdir()
        (self.locked / "claude.md").write_text("mine\n")
        self.md.symlink_to(self.locked / "claude.md")
        self.locked.chmod(0o555)
        self.addCleanup(self.locked.chmod, 0o755)

    def test_write_into_read_only_folder_puts_everything_back(self):
        before = snapshot(self.tmp)
        text = self.run_tool("install", code=1)
        self.assertIn("Any change already made was put back", text)
        self.assertEqual(before, snapshot(self.tmp))

    def test_undo_that_fails_is_reported_honestly(self):
        real = tool.write_file
        agents = self.config / "agents"

        def lock_then_fail(path, data):
            if path.parent == self.locked:
                agents.chmod(0o555)
                raise OSError("disk full")
            real(path, data)

        self.addCleanup(lambda: agents.exists() and agents.chmod(0o755))
        with mock.patch.object(tool, "write_file", lock_then_fail):
            text = self.run_tool("install", code=1)
        self.assertNotIn("put back.", text)
        self.assertIn("could not be put back", text)
        self.assertIn("snoozey-builder.md", text)


@unittest.skipIf(os.name == "nt", "links need extra rights on Windows")
class Links(Base):
    def test_linked_claude_md_updates_the_real_file_and_keeps_the_link(self):
        real = self.tmp / "dotfiles" / "claude.md"
        real.parent.mkdir()
        real.write_text("mine\n")
        self.md.symlink_to(real)
        self.assertIn("is a link", self.run_tool("plan"))
        before = snapshot(self.tmp)
        self.run_tool("install")
        self.assertTrue(self.md.is_symlink())
        self.assertIn(tool.START, real.read_text())
        self.run_tool("uninstall")
        self.assertEqual(before, snapshot(self.tmp))

    def test_linked_config_folder_works(self):
        real = self.tmp / "dotfiles"
        self.config.rmdir()
        real.mkdir()
        self.config.symlink_to(real)
        self.assert_round_trip()

    def test_dead_link_stops(self):
        self.md.symlink_to(self.tmp / "gone.md")
        before = snapshot(self.tmp)
        self.run_tool("install", code=2)
        self.assertEqual(before, snapshot(self.tmp))

    def test_agent_that_is_a_link_is_never_written_through(self):
        mine = self.tmp / "mine.md"
        mine.write_text("mine")
        self.agent.parent.mkdir()
        self.agent.symlink_to(mine)
        self.run_tool("install", code=2)
        self.assertEqual(mine.read_text(), "mine")

    def test_project_links_that_leave_the_project_stop(self):
        outside = self.tmp / "outside"
        outside.mkdir()
        (outside / "CLAUDE.md").write_text("theirs\n")
        for name in ("CLAUDE.md", ".claude"):
            with self.subTest(name=name):
                link = self.project / name
                link.symlink_to(outside / "CLAUDE.md" if name == "CLAUDE.md" else outside)
                before = snapshot(self.tmp)
                self.assertIn("leaves the project", self.run_tool("install", scope="project", code=2))
                self.assertEqual(before, snapshot(self.tmp))
                link.unlink()


class Scopes(Base):
    def test_default_folder_is_dot_claude_in_home(self):
        del os.environ["CLAUDE_CONFIG_DIR"]
        self.run_tool("install")
        self.assertTrue((self.home / ".claude" / "CLAUDE.md").is_file())
        self.assertEqual({}, snapshot(self.config))

    def test_relative_config_dir_stops(self):
        os.environ["CLAUDE_CONFIG_DIR"] = "~/somewhere"
        self.assertIn("full path", self.run_tool("install", code=2))

    def test_project_install_touches_only_the_project(self):
        (self.project / "CLAUDE.md").write_text("team rules\n")
        self.assert_round_trip("project")
        self.run_tool("install", scope="project")
        self.assertTrue((self.project / ".claude" / "agents" / "snoozey-reader.md").is_file())
        self.assertEqual({}, snapshot(self.config))

    def test_project_uses_claude_md_inside_dot_claude(self):
        inner = self.project / ".claude" / "CLAUDE.md"
        inner.parent.mkdir()
        inner.write_text("team rules\n")
        self.assert_round_trip("project")
        self.run_tool("install", scope="project")
        self.assertIn(tool.START, inner.read_text())
        self.assertFalse((self.project / "CLAUDE.md").exists())

    def test_agents_md_project_is_not_silently_switched_off(self):
        for shared in (self.project / "AGENTS.md", self.project.parent / "AGENTS.md"):
            with self.subTest(shared=shared):
                shared.write_text("shared rules\n")
                before = snapshot(self.tmp)
                self.assertIn("AGENTS.md", self.run_tool("install", scope="project", code=2))
                self.assertEqual(before, snapshot(self.tmp))
                shared.unlink()
        (self.project / "AGENTS.md").write_text("shared rules\n")
        (self.project / "CLAUDE.md").write_text("@AGENTS.md\n")
        self.assert_round_trip("project")

    def test_home_folder_is_not_a_project(self):
        self.project = self.home
        self.assertIn("personal", self.run_tool("install", scope="project", code=2))

    def test_both_scopes_gives_a_note(self):
        self.run_tool("install")
        self.assertIn("load twice", self.run_tool("plan", scope="project"))

    def test_status_names_overrides_without_printing_settings(self):
        (self.config / "settings.json").write_text(json.dumps(
            {"env": {"CLAUDE_CODE_SUBAGENT_MODEL_FORCE": "1", "API_KEY": "secret-value"}}))
        text = self.run_tool("status")
        self.assertIn("CLAUDE_CODE_SUBAGENT_MODEL_FORCE", text)
        self.assertNotIn("secret-value", text)


class Shipped(unittest.TestCase):
    def front(self, name):
        text = (SKILL / "assets" / "agents" / (name + ".md")).read_text(encoding="utf-8")
        return dict(line.split(": ", 1) for line in text.split("---\n")[1].splitlines())

    def test_agent_models_and_tools(self):
        writes = {"Edit", "Write", "NotebookEdit", "Agent"}
        builder, reader, reviewer = (self.front(name) for name in tool.AGENTS)
        self.assertEqual([a["model"] for a in (builder, reader, reviewer)], ["sonnet", "sonnet", "opus"])
        self.assertEqual(set(reader["tools"].split(", ")), {"Read", "Grep", "Glob"})
        self.assertFalse(writes & set(reviewer["tools"].split(", ")))
        self.assertIn("Edit", builder["tools"])
        self.assertNotIn("Agent", builder["tools"])

    def test_block_has_one_pair_of_markers_and_no_imports(self):
        block = tool.shipped_block()
        self.assertEqual(tool.find_block(block, Path("x")), (0, len(block)))
        self.assertIsNone(re.search(rb"(^|\s)@\S", block))


if __name__ == "__main__":
    unittest.main()
