# pvt — Security Patch Validation & Regression Testing Tool
# All building/running happens on Linux (native or WSL) or in the Docker image.

PY        ?= python3
VENV      ?= .venv
# PVT_PY is the interpreter used to run tests and the tool. Defaults to the venv; override with
# `make test PVT_PY=python3` (e.g. inside the container, which installs the deps system-wide).
PVT_PY    ?= $(VENV)/bin/python
VPY        = $(PVT_PY)
# Quote the path so a working directory containing spaces still works.
PYTHONPATH_SRC = PYTHONPATH="$(CURDIR)/src"
IMAGE     ?= pvt:latest

.PHONY: help venv test unit integration e2e scenarios docker-build docker-test clean ui

help:
	@echo "Targets:"
	@echo "  make venv         - create .venv and install deps (PyYAML, pyelftools, pytest)"
	@echo "  make test         - run unit + integration tests"
	@echo "  make e2e          - run end-to-end scenario tests (slower; builds targets)"
	@echo "  make scenarios    - build targets and run every validate scenario, checking exit codes"
	@echo "  make docker-build - build the isolated run image"
	@echo "  make docker-test  - run the full test+scenarios inside the container (--network none)"
	@echo "  make clean        - remove build/work/output artifacts"

venv:
	$(PY) -m venv $(VENV)
	$(VPY) -m pip install -q --upgrade pip
	$(VPY) -m pip install -q pyyaml pyelftools pytest

test:
	$(PYTHONPATH_SRC) $(VPY) -m pytest tests/unit tests/integration -q

unit:
	$(PYTHONPATH_SRC) $(VPY) -m pytest tests/unit -q

integration:
	$(PYTHONPATH_SRC) $(VPY) -m pytest tests/integration -q

e2e:
	$(PYTHONPATH_SRC) $(VPY) -m pytest tests/e2e -q

scenarios:
	PVT_PYTHON=$(VPY) bash scripts/run_scenarios.sh

# Local debugging web UI (developer aid; localhost only). Open http://127.0.0.1:8765
ui:
	PVT_PYTHON=$(VPY) $(PYTHONPATH_SRC) $(VPY) ui/server.py --port 8765

docker-build:
	docker build -t $(IMAGE) .

# Full offline run inside the container: tests + all scenarios, no network.
docker-test: docker-build
	docker run --rm --network none --memory 4g --pids-limit 512 $(IMAGE) \
		sh -lc 'make test && make scenarios'

clean:
	rm -rf work out examples/reports/*/ .pytest_cache $(VENV)
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
