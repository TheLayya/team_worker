"""岗位校验器的回归网：真契约必过、无结构必拒。

The samples are ASCII on purpose: Chinese test fixtures came out mojibake from
the shell and made a passing validator look broken. Adapted for the public
``role-tools/<role>/<validator>.py`` layout; only first-party validators ship.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS = ROOT / "role-tools"

CASES = [
    ("to-tickets", "ticket_splitter.py",
     "- owner: backend\n- acceptance: login works\n- scope: src/auth.py\n- goal: add login\n"),
    ("impeccable", "ui_review.py",
     "- contrast: 4.8\n- focus: 1-2-3\n- spacing: 8px\n- copy: confirm submit\n"),
    ("webapp-testing", "web_test_plan.py",
     "- step: submit form\n- expected: 200 OK\n- uncovered: IE\n- repro: npm test\n"),
    ("api-designer", "contract_lint.py",
     "- type: string\n- required: true\n- error: 404\n- idempotent: true\n- pii: mask email\n"),
    ("evidence-review", "evidence_lint.py",
     "- command: pytest tests -q\n- output: 51 passed\n- claim: verified\n- limitation: no concurrency\n"),
    ("usage-billing-review", "billing_lint.py",
     "- metering: token count\n- unit: per 1k token\n- boundary: daily 100k\n- free: first 1000\n"),
    ("network-engineering", "net_plan_lint.py",
     "- addressing: 10.0.0.0/8\n- routing: default gw\n- redundancy: dual active\n- rollback: snapshot\n"),
    ("devops-rollout-plan", "rollout_lint.py",
     "- canary: 5%\n- metric: error rate\n- trigger: over 1%\n- owner: oncall\n"
     "- deploy: kubectl set image deployment/api api=registry.example/api:2.3.0\n"
     "- rollback: kubectl rollout undo deployment/api\n"),
    ("building-accessible-ui", "a11y_lint.py",
     "- contrast: 4.6\n- label: aria-label\n- keyboard: tab reachable\n- focus: order correct\n"),
]

SOUP = ("owner acceptance scope goal contrast focus spacing copy step expected "
        "uncovered repro command output claim limitation metering unit boundary "
        "free addressing routing redundancy rollback canary metric trigger label "
        "keyboard\n")


def run_tool(validator: pathlib.Path, target: str | pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(validator), str(target), "--json", *args],
                          capture_output=True, encoding="utf-8", timeout=15)


class RoleArtifactRegression(unittest.TestCase):
    def test_rollout_requires_deploy_and_rollback_steps(self):
        validator = TOOLS / "devops-rollout-plan/rollout_lint.py"
        base = "- canary: 5%\n- metric: error rate\n- trigger: over 1%\n- owner: oncall\n"
        deploy = "- deploy: kubectl set image deployment/api api=registry.example/api:2.3.0\n"
        rollback = "- rollback: kubectl rollout undo deployment/api\n"
        cases = (
            (base, {"deploy", "rollback"}),
            (base + deploy, {"rollback"}),
            (base + rollback, {"deploy"}),
            (base + deploy + "- rollback: \t\n", {"rollback"}),
            (base + "- deploy: \t\n" + rollback, {"deploy"}),
            (base + deploy + rollback, set()),
        )
        with tempfile.TemporaryDirectory() as tmp:
            plan = pathlib.Path(tmp) / "rollout.md"
            for body, missing in cases:
                with self.subTest(missing=missing):
                    plan.write_text(body, encoding="utf-8")
                    result = run_tool(validator, plan)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.returncode, int(bool(missing)), result.stdout)
                    self.assertEqual({item["id"] for item in json.loads(result.stdout)["details"]}, missing)

    def test_release_ready_requires_three_evidence_refs(self):
        validator = TOOLS / "devops-rollout-plan/rollout_lint.py"
        base = ("- canary: 5%\n- metric: error rate\n- trigger: over 1%\n"
                "- owner: oncall\n- deploy: apply release\n- rollback: restore release\n")
        cases = (
            (base, 0),
            (base + "- release_ready: false\n", 0),
            (base + "* RELEASE-READINESS\uff1a NO\n", 0),
            (base + "release_ready: 0\n", 0),
            (base + "Do not set release_ready: true\n", 0),
            (base + "- release_ready:\ntrue\n", 0),
            (base + "- release_ready: true\n", 1),
            (base + "- release_ready\uff1a true\n", 1),
            (base + " * RELEASE-READINESS: TRUE\n", 1),
            (base + "release_ready\n", 1),
            (base + "- release-readiness\n", 1),
            (base + "- release_ready: yes\n", 1),
            (base + "- release_ready: true\n- deployment_evidence: TBD\n"
             "- rollback_evidence: pytest passed\n- rollback_health_evidence: manually restore\n", 1),
            (base + "- release_ready: true\n- deployment_evidence: ev-101\n"
             "- rollback_evidence: ev-102\n- rollback_health_evidence: ev-103\n", 0),
            (base + "- release-readiness: true\n- deployment-evidence: ev-1\n"
             "- rollback-evidence: ev-2\n- rollback-health-evidence: ev-3\n", 0),
        )
        with tempfile.TemporaryDirectory() as tmp:
            plan = pathlib.Path(tmp) / "release.md"
            for body, expected_rc in cases:
                with self.subTest(expected_rc=expected_rc, body=body):
                    plan.write_text(body, encoding="utf-8")
                    result = run_tool(validator, plan)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.returncode, expected_rc, result.stdout)

    def test_rollout_directory_counts_applicable_checks_per_file(self):
        validator = TOOLS / "devops-rollout-plan/rollout_lint.py"
        base = next(good for role, name, good in CASES if role == "devops-rollout-plan")
        plans = {
            "draft.md": "- release_ready: false\n",
            "ready.md": "- release_ready\uff1a true\n",
            "complete.md": ("- release-readiness: true\n- deployment_evidence: ev-1\n"
                            "- rollback_evidence: ev-2\n- rollback_health_evidence: ev-3\n"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, extra in plans.items():
                (pathlib.Path(tmp) / name).write_text(base + extra, encoding="utf-8")
            result = run_tool(validator, tmp)
            self.assertEqual(result.stderr, "")
            self.assertEqual(result.returncode, 1, result.stdout)
            report = json.loads(result.stdout)
            self.assertEqual((report["total"], report["pass"], report["fail"]), (6 + 9 + 9, 21, 3))
            self.assertEqual({(d["file"], d["id"]) for d in report["details"]}, {
                ("ready.md", "deployment-evidence"), ("ready.md", "rollback-evidence"),
                ("ready.md", "rollback-health-evidence"),
            })

    def test_fields_must_be_nonempty_and_colocated_in_every_artifact(self):
        for role, name, good in CASES:
            validator = TOOLS / role / name
            fields = good.splitlines()
            blank = "\n".join(f"{line.split(':', 1)[0]}: \t" for line in fields)
            partial = "\n".join([f"{fields[0].split(':', 1)[0]}: \t", *fields[1:]])
            cases = (
                ("valid-file", [good], False, "ok"),
                ("valid-directory", [good, good], True, "ok"),
                ("empty-fields", [blank], False, "needs_fix"),
                ("one-empty-field", [partial], False, "needs_fix"),
                ("split-fields", fields, True, "needs_fix"),
                ("good-next-to-incomplete", [good, fields[0]], True, "needs_fix"),
                ("empty-directory", [], True, "needs_fix"),
            )
            if role == "impeccable":
                cases += (("unrelated-contrast-number", [partial + "\n- spacing: 5.5rem"], False, "needs_fix"),
                          ("higher-contrast", [good.replace("4.8", "5.5")], False, "ok"))
            for case, contents, directory, expected in cases:
                with self.subTest(role=f"{role}/{name}", case=case), tempfile.TemporaryDirectory() as tmp:
                    folder = pathlib.Path(tmp)
                    for index, text in enumerate(contents):
                        (folder / f"{index}.md").write_text(text + "\n", encoding="utf-8")
                    target = folder if directory else folder / "0.md"
                    result = run_tool(validator, target)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.returncode, int(expected != "ok"))
                    self.assertEqual(json.loads(result.stdout)["verdict"], expected)


class RoleValidatorTwoWay(unittest.TestCase):
    def _run(self, validator: pathlib.Path, text: str) -> int:
        with tempfile.TemporaryDirectory(prefix="role-tools-") as tmp:
            (pathlib.Path(tmp) / "sample.md").write_text(text, encoding="utf-8")
            result = subprocess.run([sys.executable, "-X", "utf8", "-B", str(validator), tmp],
                                    capture_output=True, encoding="utf-8", timeout=30)
            return result.returncode

    def test_every_role_validator_is_two_way(self):
        """Good contract passes, keyword soup is rejected."""
        failures = []
        for role, name, good in CASES:
            validator = TOOLS / role / name
            if not validator.is_file():
                failures.append(f"{role}/{name}: validator missing")
                continue
            rc_good = self._run(validator, good)
            rc_bad = self._run(validator, SOUP)
            if rc_good != 0:
                failures.append(f"{role}/{name}: good contract rejected (rc={rc_good})")
            if rc_bad == 0:
                failures.append(f"{role}/{name}: keyword soup accepted")
        self.assertEqual(failures, [], "\n".join(failures))

    def test_adr_validator_two_way(self):
        validator = TOOLS / "architecture-decision-records/adr_validator.py"
        good = ("# 0001-use-queue\n\n- Status: accepted\n\n## Context\n"
                "The queue decouples intake from processing.\n\n## Decision\n"
                "Use a durable queue with at-least-once delivery.\n\n## Consequences\n"
                "Operators must monitor retries and dead letters.\n")
        with tempfile.TemporaryDirectory() as tmp:
            folder = pathlib.Path(tmp)
            (folder / "0001-use-queue.md").write_text(good, encoding="utf-8")
            self.assertEqual(run_tool(validator, folder).returncode, 0)
            (folder / "0001-use-queue.md").write_text(
                good.replace("## Decision\nUse a durable queue with at-least-once delivery.\n\n", ""),
                encoding="utf-8")
            self.assertEqual(run_tool(validator, folder).returncode, 1)


if __name__ == "__main__":
    unittest.main()
