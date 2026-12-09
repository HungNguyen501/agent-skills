# Run from the hub root. `make help` lists the targets.
PYTHON  ?= python3
UV      ?= uv
# cc = Claude Code (.claude/skills, CLAUDE.md), codex = Codex (.agents/skills, AGENTS.md)
AGENT   ?= cc
SCAFFOLD = skills/scaffolding/scaffold-agent-repo-$(AGENT)/scripts/scaffold.py
TAB      = $(shell printf '\t')
# pipefail needs bash. Without it a pipeline reports only its last command, so a failed scaffold script looks like success.
SHELL    = /bin/bash

.DEFAULT_GOAL := help
.PHONY: help list list-hub list-vendor scaffold submodules validate build check test

help:
	@echo "Skills"
	@echo "  make list                  every installable skill: hub and vendored, with origin"
	@echo "  make list-hub              hub skills only"
	@echo "  make list-vendor [VENDOR=dbt-agent-skills]   vendored skills, optionally one repo"
	@echo "  make scaffold DEST=../repo SKILLS=a,b [AGENT=cc|codex] [DRY=1] [FORCE=1]"
	@echo "                             copy skills into DEST (relative to this directory); DRY=1 prints the plan only"
	@echo "  make submodules            fetch vendor/ (needed on a fresh clone)"
	@echo "Development"
	@echo "  make validate | build | check | test"

# Tab-separated rows (name, origin, description) become aligned columns. The description is cut to one line.
define show
	@set -o pipefail; $(PYTHON) $(SCAFFOLD) --hub . --list $(1) | awk -F'\t' -v only="$(2)" 'only == "" || index($$2, only) { print }' | column -t -s '$(TAB)' | cut -c1-160
endef

list:
	$(call show,all,)

list-hub:
	$(call show,hub,)

# VENDOR narrows to one repo by matching the origin column (vendor/<repo>).
list-vendor:
	$(call show,vendor,$(if $(VENDOR),vendor/$(VENDOR),))

scaffold:
	@test -n "$(DEST)" -a -n "$(SKILLS)" || { echo "usage: make scaffold DEST=../repo SKILLS=a,b [AGENT=cc|codex] [DRY=1] [FORCE=1]"; exit 2; }
	@test -f "$(SCAFFOLD)" || { echo "error: AGENT must be cc or codex (no $(SCAFFOLD))"; exit 2; }
	$(PYTHON) $(SCAFFOLD) --hub . --dest "$(DEST)" --skills "$(SKILLS)" $(if $(DRY),--dry-run) $(if $(FORCE),--force)

submodules:
	git submodule update --init --recursive

validate:
	$(UV) run python scripts/validate.py

build:
	$(UV) run python scripts/build.py

check:
	$(UV) run python scripts/build.py --check

test:
	$(UV) run pytest
