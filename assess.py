"""Read-only EKS fleet review. Unknown evidence cannot pass an upgrade gate."""

import argparse
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import subprocess

import yaml

CAL = json.loads(Path(__file__).with_name("calendar.json").read_text())
RATES = {k: Decimal(v) for k, v in CAL["rates_usd"].items()}
REMOVED = {
    ("extensions/v1beta1", "Deployment"): 16,
    ("apps/v1beta1", "Deployment"): 16,
    ("apps/v1beta2", "Deployment"): 16,
    ("extensions/v1beta1", "Ingress"): 22,
    ("networking.k8s.io/v1beta1", "Ingress"): 22,
    ("batch/v1beta1", "CronJob"): 25,
    ("policy/v1beta1", "PodDisruptionBudget"): 25,
    ("policy/v1beta1", "PodSecurityPolicy"): 25,
    ("autoscaling/v2beta2", "HorizontalPodAutoscaler"): 26,
    ("flowcontrol.apiserver.k8s.io/v1beta3", "FlowSchema"): 32,
    ("flowcontrol.apiserver.k8s.io/v1beta3", "PriorityLevelConfiguration"): 32,
}


def support(version, day):
    if version not in CAL["versions"]:
        return "UNKNOWN"
    start, boundary, end = map(date.fromisoformat, CAL["versions"][version])
    if not start <= day < end:
        return "UNSUPPORTED"
    return "STANDARD" if day < boundary else "EXTENDED"


def adjacent(version, step=1):
    return f"1.{int(version.split('.')[1]) + step}"


def rollback(cluster, now):
    prior = cluster.get("previous")
    stamp = cluster.get("upgraded_at")
    if not prior or not stamp:
        return "unverified"
    at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    if at.tzinfo is None:
        raise ValueError("Upgrade time must include UTC offset")
    if (
        cluster["version"] not in CAL["versions"]
        or support(cluster["version"], now.date()) not in RATES
        or adjacent(cluster["version"], -1) != prior
        or not timedelta(0) <= now - at < timedelta(days=7)
        or cluster.get("status") != "ACTIVE"
        or cluster.get("upgrade_kind") not in {"manual-in-place", "auto-standard"}
        or cluster.get("previous_features_compatible") is not True
    ):
        return "hold"
    previous_state = support(prior, now.date())
    if previous_state not in RATES or (
        previous_state == "EXTENDED" and cluster.get("policy") != "EXTENDED"
    ):
        return "hold"
    return "verify with AWS before rollback"


def inspect(resources, target):
    issues = []
    if not resources:
        return ["rendered manifests missing"]
    for doc in resources:
        if doc.get("kind") == "List":
            issues.extend(inspect(doc.get("items", []), target))
            continue
        api, kind = doc["apiVersion"], doc["kind"]
        name = doc["metadata"]["name"]
        if REMOVED.get((api, kind), 999) <= int(target.split(".")[1]):
            issues.append(f"{name} uses removed {api} {kind}")
            continue
        if kind in {"Deployment", "StatefulSet", "DaemonSet"}:
            containers = (
                doc.get("spec", {})
                .get("template", {})
                .get("spec", {})
                .get("containers", [])
            )
            if not containers:
                issues.append(f"{name} missing containers")
            for container in containers:
                if not container.get("readinessProbe"):
                    issues.append(f"{name}/{container['name']} missing readiness probe")
                image = container["image"].rsplit("/", 1)[-1]
                if ":" not in image or image.endswith(":latest"):
                    issues.append(f"{name} image floats")
    if not any(
        r["kind"] in {"Deployment", "StatefulSet", "DaemonSet", "List"}
        for r in resources
    ):
        issues.append("no supported workload rendered")
    return issues


def evaluate(cluster, resources, now, hours):
    version = cluster["version"]
    state = support(version, now.date())
    target = cluster.get("target") or (
        adjacent(version) if version in CAL["versions"] else "?"
    )
    issues = []
    if cluster.get("status") != "ACTIVE":
        issues.append("cluster not active")
    if state not in RATES:
        issues.append("version outside known support")
    if version not in CAL["versions"] or target != adjacent(version):
        issues.append("target must advance one minor")
    if support(target, now.date()) not in RATES:
        issues.append("target not in supported calendar")
    else:
        issues.extend(inspect(resources, target))
    if cluster.get("policy") not in {"EXTENDED", "STANDARD"}:
        issues.append("verify support policy")
    if state == "EXTENDED" and cluster.get("policy") != "EXTENDED":
        issues.append("reconcile version and upgrade policy")
    if cluster.get("insights") != "PASSING":
        issues.append("review upgrade insights")
    if cluster.get("validated_target") != target:
        issues.append("target evidence missing or stale")
    if not cluster.get("addons"):
        issues.append("verify add-on inventory")
    for addon, compatible in cluster.get("addons", {}).items():
        if compatible is not True:
            issues.append(f"validate or upgrade {addon}")
    if not cluster.get("nodes") or any(v != version for v in cluster["nodes"]):
        issues.append("check node group version skew")
    if cluster.get("regression") != "passed":
        issues.append("target application test required")
    if cluster.get("recovery") != "rehearsed":
        issues.append("recovery rehearsal required")
    premium = None
    if state in RATES:
        premium = str((RATES[state] - RATES["STANDARD"]) * hours)
    return dict(
        name=cluster["name"],
        version=version,
        support=state,
        target=target,
        standard_end=CAL["versions"].get(version, [None, None])[1],
        extra_usd=premium,
        rollback=rollback(cluster, now),
        issues=issues,
        decision="HOLD" if issues else "STAGING REVIEW",
    )


def assess(fleet, resources, now, hours=720):
    if (
        not 0 < hours <= 8760
        or not fleet
        or len({c["name"] for c in fleet}) != len(fleet)
    ):
        raise ValueError("Invalid hours, empty fleet or duplicate names")
    if now.tzinfo is None:
        raise ValueError("Specify a timezone")
    now = now.astimezone(timezone.utc)
    rows = [evaluate(c, resources, now, hours) for c in fleet]
    known = sum(
        (Decimal(r["extra_usd"]) for r in rows if r["extra_usd"] is not None),
        Decimal(0),
    )
    return dict(
        as_of=now.isoformat(),
        hours=hours,
        known_extra_usd=str(known),
        unpriced=sum(r["extra_usd"] is None for r in rows),
        clusters=rows,
    )


def collect(region):
    def aws(action, *args):
        return json.loads(
            subprocess.check_output(
                [
                    "aws",
                    "eks",
                    action,
                    "--region",
                    region,
                    "--output",
                    "json",
                    "--no-cli-pager",
                    *args,
                ],
                timeout=90,
            )
        )

    fleet = []
    for name in aws("list-clusters")["clusters"]:
        details = aws("describe-cluster", "--name", name)["cluster"]
        version = details["version"]
        target = adjacent(version)
        selector = ["--cluster-name", name]
        groups = aws("list-nodegroups", *selector)["nodegroups"]
        nodes = [
            aws("describe-nodegroup", *selector, "--nodegroup-name", g)["nodegroup"][
                "version"
            ]
            for g in groups
        ]
        addons = {}
        for addon in aws("list-addons", *selector)["addons"]:
            installed = aws("describe-addon", *selector, "--addon-name", addon)["addon"]
            available = aws(
                "describe-addon-versions",
                "--addon-name",
                addon,
                "--kubernetes-version",
                target,
            )["addons"]
            versions = {
                v["addonVersion"] for a in available for v in a["addonVersions"]
            }
            addons[addon] = (
                installed["status"] == "ACTIVE"
                and installed["addonVersion"] in versions
            )
        insights = aws("list-insights", *selector)["insights"]
        checks = [
            i["insightStatus"]["status"]
            for i in insights
            if i["category"] == "UPGRADE_READINESS" and i["kubernetesVersion"] == target
        ]
        fleet.append(
            dict(
                name=name,
                version=version,
                status=details["status"],
                target=target,
                validated_target=target,
                nodes=nodes,
                addons=addons,
                policy=details.get("upgradePolicy", {}).get("supportType"),
                insights="PASSING"
                if checks and set(checks) == {"PASSING"}
                else "REVIEW",
            )
        )
    return fleet


def markdown(data):
    lines = [
        "# EKS upgrade assessment",
        "",
        f"As of {data['as_of']}. Holding today's support tier constant for {data['hours']} hours "
        f"adds USD {data['known_extra_usd']} above standard pricing across known clusters. "
        f"Unpriced clusters: {data['unpriced']}. This is exposure before migration costs.",
        "",
        "| Cluster | Current | Standard ends | Target | Premium USD | Decision |",
        "|---|---|---|---|---:|---|",
    ]
    for row in data["clusters"]:
        lines.append(
            "| {name} | {version} | {standard_end} | {target} | {extra_usd} | {decision} |".format(
                **row
            )
        )
    for row in data["clusters"]:
        lines.extend(
            [
                "",
                "## " + row["name"],
                "",
                "Current rollback assessment: " + row["rollback"],
                "",
            ]
        )
        lines.extend("- " + issue for issue in row["issues"])
        if not row["issues"]:
            lines.append(
                "Proceed to staging review. Obtain change approval before production."
            )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--fleet", type=Path)
    source.add_argument("--collect-region")
    parser.add_argument("--manifests", type=Path)
    parser.add_argument("--as-of", type=datetime.fromisoformat)
    parser.add_argument("--hours", type=int, default=720)
    parser.add_argument("--markdown", action="store_true")
    args = parser.parse_args()
    if args.collect_region:
        print(json.dumps(collect(args.collect_region), indent=2))
    else:
        resources = (
            [d for d in yaml.safe_load_all(args.manifests.read_text()) if d]
            if args.manifests
            else []
        )
        report = assess(
            json.loads(args.fleet.read_text()),
            resources,
            args.as_of or datetime.now(timezone.utc),
            args.hours,
        )
        print(
            markdown(report).rstrip() if args.markdown else json.dumps(report, indent=2)
        )
        if any(c["issues"] for c in report["clusters"]):
            raise SystemExit(2)
