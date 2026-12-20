# EKS upgrade readiness lab

Which clusters are paying an extended support premium, and what would stop their next upgrade?

The [example assessment](evidence/assessment.md) puts one synthetic 1.34 cluster on hold for an add-on and missing application evidence. At the December 2026 list rates, 720 hours at the extended tier adds **$360 per cluster**. The second fixture can proceed to staging review. No customer accounts or bills are included.

## Rehearsal results

On December 20, 2026, the same Helm application ran in three disposable single-node kind clusters. Each run checked the Kubernetes server version, submitted manifests for server-side validation, exercised a removed API and verified a real HTTP response through the API server's Service proxy.

| Kubernetes | Current manifests | Removed Deployment API | Bad release detected | Order restored |
|---|---|---|---|---|
| [1.34.11](evidence/1.34.11.json) | Accepted | Rejected | Yes | Yes |
| [1.35.8](evidence/1.35.8.json) | Accepted | Rejected | Yes | Yes |
| [1.36.4](evidence/1.36.4.json) | Accepted | Rejected | Yes | Yes |

The second release stays ready and returns HTTP 200 with the wrong order. The test checks the body, rolls back to Helm revision 1 and verifies the original response. These independent clusters exercise workload portability and application rollback. They do not measure an AWS control-plane change, live traffic continuity or data migration.

## Reproduce

Use Python 3.11+, PyYAML, Make and Helm 3. Live local rehearsals add Linux x86-64, Docker Engine, kubectl 1.35, kind 0.33, curl, sha256sum and OpenSSL. Run from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
make check
make sample
make setup
make e2e
```

The optional setup target installs the checksum-verified kind binary locally. The runner creates one cluster at a time with a dedicated kubeconfig and deletes each node on exit. Docker keeps the cached images. Fresh observations go to a timestamped directory under results/.

## Use an approved inventory

```sh
mkdir -p results
aws sts get-caller-identity
python3 assess.py --collect-region us-east-1 > results/fleet.json
helm template orders chart > results/rendered.yaml
python3 assess.py --fleet results/fleet.json --manifests results/rendered.yaml --markdown
```

The regional collector uses AWS CLI list and describe operations for EKS clusters, managed node groups, managed add-ons, available add-on versions and upgrade insights. Check the account first. Never commit customer inventory. Collection was tested with mocked AWS CLI responses. The report requires regression and recovery evidence to be added after a rehearsal. See [the input example](fixtures/fleet.json). Use separate runs for workloads with different manifests. The sample chart illustrates the schema and cannot validate a customer's workloads.

Exit 2 from a completed assessment means at least one hold. Exit 0 means the supplied checks support staging review. Input errors also return nonzero. The report flags missing evidence, unsupported calendar entries, version skips, node skew, selected removed APIs, absent readiness probes, unpinned tags and incompatible add-ons. The static rule list covers selected cases. Check CRDs, controllers, webhooks, IAM, storage and full server-side validation separately.

## Economics and recovery

The [calendar snapshot](calendar.json) uses the [AWS version calendar](https://docs.aws.amazon.com/eks/latest/userguide/kubernetes-versions.html) and [list rates](https://aws.amazon.com/eks/pricing/) checked on December 20, 2026. Refresh both before a new assessment. Exposure equals the current hourly premium multiplied by the supplied hours. This holds today's tier constant and excludes worker nodes, migration work, negotiated rates and overlapping environments. Unknown and retired versions stay unpriced.

The [operations guide](OPERATIONS.md) separates Helm recovery from [EKS control-plane rollback](https://docs.aws.amazon.com/eks/latest/userguide/rollback-cluster.html). This tool does not modify AWS resources.
