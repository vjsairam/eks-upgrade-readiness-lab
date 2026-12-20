.PHONY: setup check sample e2e
setup:
	bash scripts/setup-kind.sh
check:
	python3 -m unittest discover -s tests -v
	helm lint chart
	bash -n scripts/rehearse.sh
sample:
	python3 assess.py --fleet fixtures/fleet.json --manifests fixtures/checkout.yaml --as-of 2026-12-20T00:00:00Z --markdown || test $$? = 2
e2e: check
	bash scripts/rehearse.sh
