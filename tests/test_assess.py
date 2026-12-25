from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import shutil
import unittest
from unittest.mock import patch

import yaml

from assess import assess, collect, inspect, markdown, rollback, support

DAY = datetime(2026, 12, 20, tzinfo=timezone.utc)
FLEET = json.loads(Path("fixtures/fleet.json").read_text())
DOCS = list(yaml.safe_load_all(Path("fixtures/checkout.yaml").read_text()))


REPLIES = {
    "list-clusters": {"clusters": ["example"]},
    "describe-cluster": {"cluster": {"version": "1.35", "status": "ACTIVE"}},
    "list-nodegroups": {"nodegroups": ["cpu"]},
    "describe-nodegroup": {"nodegroup": {"version": "1.35"}},
    "list-addons": {"addons": ["dns"]},
    "describe-addon": {"addon": {"addonVersion": "v1", "status": "ACTIVE"}},
    "describe-addon-versions": {
        "addons": [{"addonVersions": [{"addonVersion": "v2"}]}]
    },
    "list-insights": {"insights": []},
}

# The CLI skeleton accepts calls with required options missing, so check them here.
REQUIRED = {
    "list-clusters": set(),
    "describe-cluster": {"--name"},
    "list-nodegroups": {"--cluster-name"},
    "describe-nodegroup": {"--cluster-name", "--nodegroup-name"},
    "list-addons": {"--cluster-name"},
    "describe-addon": {"--cluster-name", "--addon-name"},
    "describe-addon-versions": {"--addon-name", "--kubernetes-version"},
    "list-insights": {"--cluster-name"},
}


class Assessment(unittest.TestCase):
    def test_calendar_boundaries(self):
        for day, expected in (
            ("2026-12-01", "STANDARD"),
            ("2026-12-02", "EXTENDED"),
            ("2027-12-02", "UNSUPPORTED"),
        ):
            self.assertEqual(
                support("1.34", datetime.fromisoformat(day).date()), expected
            )
        self.assertEqual(support("1.99", DAY.date()), "UNKNOWN")

    def test_cost_scales_with_cluster_hours(self):
        for n in (1, 10, 25, 50, 100):
            report = assess([dict(FLEET[0], name=str(i)) for i in range(n)], DOCS, DAY)
            self.assertEqual(report["known_extra_usd"], f"{360 * n}.00")
        self.assertEqual(assess(FLEET, DOCS, DAY, 1)["known_extra_usd"], "0.50")

    def test_unpriced_is_visible(self):
        data = assess([dict(FLEET[1], version="2.0")], DOCS, DAY)
        self.assertEqual(data["unpriced"], 1)
        self.assertIsNone(data["clusters"][0]["extra_usd"])
        self.assertEqual(data["clusters"][0]["decision"], "HOLD")

    def test_data_errors(self):
        for fleet, hours in (([], 1), (FLEET * 2, 1), (FLEET, 0), (FLEET, -1)):
            with self.assertRaises(ValueError):
                assess(fleet, DOCS, DAY, hours)

    def test_no_skipping_or_reusing_evidence(self):
        for change in (
            dict(target="1.37"),
            dict(validated_target="1.34"),
            dict(nodes=[]),
            dict(nodes=["1.34"]),
            dict(addons={}),
            dict(insights=None),
            dict(status="UPDATING"),
            dict(regression=None),
            dict(recovery=None),
        ):
            with self.subTest(change=change):
                data = assess([dict(FLEET[1], **change)], DOCS, DAY)
                self.assertEqual(data["clusters"][0]["decision"], "HOLD")

    def test_workload(self):
        self.assertEqual(inspect(DOCS, "1.36"), [])
        self.assertTrue(inspect([], "1.36"))
        doc = yaml.safe_load(Path("fixtures/removed.yaml").read_text())
        self.assertIn("removed", inspect([doc], "1.35")[0])
        copy = json.loads(json.dumps(DOCS))
        container = copy[1]["spec"]["template"]["spec"]["containers"][0]
        container.pop("readinessProbe")
        container["image"] = "nginx:latest"
        self.assertEqual(len(inspect(copy, "1.36")), 2)

    def test_rollback_boundaries(self):
        valid = FLEET[1]
        self.assertIn("verify", rollback(valid, DAY))
        for change in (
            dict(previous="1.33"),
            dict(policy="STANDARD"),
            dict(status="UPDATING"),
            dict(upgrade_kind="auto-extended"),
            dict(previous_features_compatible=False),
            dict(upgraded_at=(DAY - timedelta(days=7)).isoformat()),
            dict(upgraded_at=(DAY + timedelta(days=1)).isoformat()),
        ):
            self.assertEqual(rollback(dict(valid, **change), DAY), "hold")
        self.assertEqual(rollback(FLEET[0], DAY), "unverified")

    def test_report_and_exit_codes(self):
        proc = subprocess.run(
            [
                "python3",
                "assess.py",
                "--fleet",
                "fixtures/fleet.json",
                "--as-of",
                DAY.isoformat(),
                "--manifests",
                "fixtures/checkout.yaml",
                "--markdown",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, Path("evidence/assessment.md").read_text())
        self.assertIn("STAGING REVIEW", markdown(assess(FLEET, DOCS, DAY)))

    @patch("assess.subprocess.check_output")
    def test_collector_read_only(self, call):
        def reply(args, timeout):
            self.assertIn(args[2].split("-")[0], ["list", "describe"])
            self.assertLessEqual(REQUIRED[args[2]], set(args))
            return json.dumps(REPLIES[args[2]])

        call.side_effect = reply
        (item,) = collect("us-east-1")
        self.assertEqual(item["addons"], {"dns": False})
        self.assertEqual(item["insights"], "REVIEW")
        self.assertEqual(assess([item], DOCS, DAY)["clusters"][0]["decision"], "HOLD")

    def test_chart_and_rehearsal_evidence(self):
        rendered = subprocess.check_output(
            ["helm", "template", "orders", "chart"], text=True
        )
        self.assertEqual(list(yaml.safe_load_all(rendered)), DOCS)
        for line in Path("nodes.lock").read_text().splitlines():
            version = line.split()[0]
            record = json.loads(Path(f"evidence/{version}.json").read_text())
            self.assertEqual("v" + version, record["kubernetes"])
            self.assertTrue(
                record["server_validation"] and record["removed_api_rejected"]
            )
            self.assertEqual(record["initial"], record["recovered"])
            self.assertNotEqual(record["initial"], record["injected"])

    @unittest.skipUnless(shutil.which("aws"), "AWS CLI missing")
    def test_collector_cli_options(self):
        # Parse the exact argument vectors locally, without credentials or network calls.
        execute = subprocess.check_output
        env = {
            "PATH": os.environ["PATH"],
            "AWS_CONFIG_FILE": os.devnull,
            "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
            "AWS_EC2_METADATA_DISABLED": "true",
        }
        seen = set()

        def skeleton(args, timeout):
            action = args[2]
            self.assertIn(action, REPLIES)
            self.assertNotIn("--no-cli-pager", args)
            output = execute(
                args + ["--no-sign-request", "--generate-cli-skeleton", "input"],
                timeout=timeout,
                env=env,
            )
            self.assertIsInstance(json.loads(output), dict)
            seen.add(action)
            return json.dumps(REPLIES[action])

        with patch("assess.subprocess.check_output", side_effect=skeleton):
            (row,) = collect("us-east-1")
        self.assertEqual(row["target"], "1.36")
        self.assertEqual(seen, set(REPLIES))
