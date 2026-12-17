"""Regression checks for the Alfred UI's delegation to localbackup."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch

from integrations.alfred import alfred_workflow_bridge as bridge
from integrations.alfred.install_alfred_workflow import BACKUP_NOTIFICATION, KEEP, install, transform


class AlfredWorkflowBridgeTests(unittest.TestCase):
    def test_manual_backup_uses_cli_and_returns_both_paths(self):
        output = StringIO()
        result = {"results": [{"archives": [
            {"path": "/tmp/preferences.zip"}, {"path": "/tmp/workflow-data.zip"},
        ]}]}
        with patch.object(bridge, "call", return_value=result) as cli, redirect_stdout(output):
            bridge.backup("now")
        cli.assert_called_once_with("now", "alfred")
        self.assertEqual(output.getvalue().splitlines(), ["/tmp/preferences.zip", "/tmp/workflow-data.zip"])

    def test_status_warns_about_legacy_schedule(self):
        output = StringIO()
        result = {"results": [{
            "loaded": False, "installed": False, "legacy_alfred_loaded": True,
            "configured": "weekly", "weekday": "monday", "time": "03:00",
        }]}
        with patch.object(bridge, "call", return_value=result) as cli, redirect_stdout(output):
            bridge.status()
        cli.assert_called_once_with("status", "alfred")
        self.assertIn("Conflicting Alfred schedule", json.loads(output.getvalue())["items"][0]["title"])

    def test_restore_keeps_installed_workflow(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            current, saved = root / "current", root / "saved"
            current.mkdir()
            saved.mkdir()
            (current / "old-script.py").write_text("old")
            (saved / "localbackup_bridge.py").write_text("new")
            bridge.keep_installed_workflow(current, saved)
            self.assertEqual((current / "localbackup_bridge.py").read_text(), "new")
            self.assertFalse((current / "old-script.py").exists())

    def test_archive_menu_abbreviates_only_paths_under_home(self):
        home = Path("/Users/example")
        own = home / "archives/Alfred Backup One.zip"
        outside = home.with_name("example-other") / "Alfred Backup Two.zip"
        result = {"results": [{"archives": [
            {"kind": "preferences", "path": str(own)},
            {"kind": "preferences", "path": str(outside)},
        ]}]}
        output = StringIO()
        with patch.object(Path, "home", return_value=home), patch.object(bridge, "call", return_value=result):
            with redirect_stdout(output):
                bridge.archives()
        items = json.loads(output.getvalue())["items"]
        self.assertEqual(items[0]["subtitle"], "~/archives/Alfred Backup One.zip")
        self.assertEqual(items[1]["subtitle"], str(outside))
        self.assertEqual([item["arg"] for item in items], [str(own), str(outside)])


class AlfredWorkflowInstallerTests(unittest.TestCase):
    def unconverted_graph(self):
        return {
            "bundleid": "local.kevinmuka.alfred.backuppreferences",
            "objects": [{"uid": uid, "config": {}} for uid in KEEP],
            "uidata": {uid: {} for uid in KEEP},
            "connections": {},
            "variables": {"backup_prefix": "Alfred Backup "},
            "userconfigurationconfig": [
                {"variable": name} for name in (
                    "backup_keyword", "backup_target", "backup_time", "backup_frequency",
                    "backup_weekday", "backup_count", "confirm_restore",
                )
            ],
        }
    def test_converted_graph_has_one_backup_implementation(self):
        result = transform(self.unconverted_graph())
        self.assertEqual([item["variable"] for item in result["userconfigurationconfig"]], [
            "backup_keyword", "confirm_restore",
        ])
        scripts = [item["config"].get("script", "") for item in result["objects"]]
        self.assertEqual(sum("localbackup_bridge.py" in script for script in scripts), 6)
        self.assertFalse(any("launchctl" in script or "/usr/bin/ditto" in script for script in scripts))

    def test_refresh_keeps_custom_notification_and_preferences(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            workflow = root / "workflow"
            workflow.mkdir()
            backup_root = root / "backup"
            backup_root.mkdir()
            info = transform(self.unconverted_graph())
            notification = next(item for item in info["objects"] if item["uid"] == BACKUP_NOTIFICATION)
            notification["type"] = "alfred.workflow.action.script"
            notification["config"] = {"script": './notificator "Backup complete"'}
            files = {
                "info.plist": plistlib.dumps(info, fmt=plistlib.FMT_BINARY),
                "prefs.plist": plistlib.dumps({"backup_keyword": "backup", "notification_sound": "ping"}),
                "notificator": b"custom notifier",
            }
            for name, content in files.items():
                (workflow / name).write_bytes(content)
            (workflow / "notifier-link").symlink_to("notificator")
            (workflow / "dangling-link").symlink_to("missing-script")
            (workflow / "localbackup_bridge.py").write_text("old bridge")
            with patch("integrations.alfred.install_alfred_workflow.tempfile.mkdtemp", return_value=str(backup_root)):
                saved = install(workflow)
            for name, content in files.items():
                self.assertEqual((workflow / name).read_bytes(), content)
            self.assertEqual((saved / "localbackup_bridge.py").read_text(), "old bridge")
            self.assertEqual((saved / "notifier-link").readlink(), Path("notificator"))
            self.assertEqual((saved / "dangling-link").readlink(), Path("missing-script"))
            self.assertIn(b"def main()", (workflow / "localbackup_bridge.py").read_bytes())


if __name__ == "__main__":
    unittest.main()
