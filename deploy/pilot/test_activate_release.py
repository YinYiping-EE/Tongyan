"""Tests for staged activation and rollback using temporary release directories."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main, skipUnless
from unittest.mock import patch

import activate_release as pilot


@skipUnless(os.name == "posix", "Requires the Ubuntu pilot's symlink semantics")
class PilotActivationTests(TestCase):
    version = "abcdef1"
    schema = "008_resource_link_status"

    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name).resolve()
        self.api = folder / "api"
        self.site = folder / "site"
        self.old_api = self.api / "releases/0123456"
        self.old_site = self.site / "releases/1234567"
        self.api_candidate = self.api / "releases" / self.version
        self.site_candidate = self.site / "releases" / self.version
        for root, previous in [(self.api, self.old_api), (self.site, self.old_site)]:
            previous.mkdir(parents=True)
            (root / "current").symlink_to(previous)
        runtime = self.api_candidate / "backend/.venv/bin/python"
        runtime.parent.mkdir(parents=True)
        runtime.touch()
        index = self.site_candidate / "public/tongyan-pilot/index.html"
        index.parent.mkdir(parents=True)
        index.touch()
        source = {"commit": self.version + "2" * 33, "dirty": False}
        (self.api_candidate / ".prepared.json").write_text(json.dumps({"source": source, "schema": self.schema}))
        (self.site_candidate / "manifest.json").write_text(json.dumps({"source": source, "kind": "live-catalog"}))
        self.health = patch.object(pilot, "ready_schema", return_value=self.schema).start()
        self.restart = patch.object(pilot, "restart_api").start()
        self.addCleanup(patch.stopall)

    def links(self):
        return tuple(pilot.linked_release(root) for root in (self.api, self.site))

    def test_preflight_keeps_existing_links(self):
        result = pilot.activate(self.api, self.site, self.version, check_only=True)
        self.assertEqual(result["status"], "ready_to_activate")
        self.assertEqual(self.links(), (self.old_api, self.old_site))
        self.restart.assert_not_called()

    def test_activate_and_repeat_without_another_restart(self):
        result = pilot.activate(self.api, self.site, self.version)
        self.assertEqual(result["status"], "activated")
        self.assertEqual(self.links(), (self.api_candidate, self.site_candidate))
        self.assertEqual(pilot.activate(self.api, self.site, self.version)["status"], "already_current")
        self.restart.assert_called_once()

    def test_bad_candidate_health_restores_old_release(self):
        self.health.side_effect = [self.schema, RuntimeError("not ready"), self.schema]
        with self.assertRaisesRegex(RuntimeError, "previous release restored"):
            pilot.activate(self.api, self.site, self.version)
        self.assertEqual(self.links(), (self.old_api, self.old_site))
        self.assertEqual(self.restart.call_count, 2)

    def test_schema_mismatch_rejected_before_switching(self):
        self.health.return_value = "007_recruitment_event_index"
        with self.assertRaisesRegex(RuntimeError, "differs from prepared schema"):
            pilot.activate(self.api, self.site, self.version)
        self.assertEqual(self.links(), (self.old_api, self.old_site))
        self.restart.assert_not_called()

    def test_site_switch_failure_restores_the_backend(self):
        switch = pilot.switch

        def broken_site_switch(current, target):
            if target == self.site_candidate:
                raise PermissionError("site link could not be replaced")
            switch(current, target)

        with patch.object(pilot, "switch", side_effect=broken_site_switch):
            with self.assertRaisesRegex(RuntimeError, "previous release restored"):
                pilot.activate(self.api, self.site, self.version)
        self.assertEqual(self.links(), (self.old_api, self.old_site))
        self.assertEqual(self.restart.call_count, 2)

    def test_different_frontend_commit_is_rejected(self):
        other = {"source": {"commit": "5" * 40, "dirty": False}, "kind": "live-catalog"}
        (self.site_candidate / "manifest.json").write_text(json.dumps(other))
        with self.assertRaisesRegex(ValueError, "same clean Git commit"):
            pilot.activate(self.api, self.site, self.version)
        self.assertEqual(self.links(), (self.old_api, self.old_site))
        self.restart.assert_not_called()

    def test_release_cannot_point_to_an_unrelated_directory(self):
        self.site_candidate.rename(self.site / "relocated")
        self.site_candidate.symlink_to(self.site / "relocated")
        with self.assertRaisesRegex(ValueError, "missing or redirected"):
            pilot.activate(self.api, self.site, self.version)
        self.assertEqual(self.links(), (self.old_api, self.old_site))
        self.restart.assert_not_called()


if __name__ == "__main__":
    main()
