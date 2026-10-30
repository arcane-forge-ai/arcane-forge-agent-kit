PYTHON ?= python3
# Current Codex user-skill location. Override for another host or older installation.
SKILLS_DIR ?= $(HOME)/.agents/skills
# Preserve the previous explicit CODEX_HOME override for existing callers.
ifdef CODEX_HOME
SKILLS_DIR := $(CODEX_HOME)/skills
endif
SKILL_NAME := arcane-forge-game-agent
SKILL_SRC := skills/$(SKILL_NAME)
SKILL_DEST := $(SKILLS_DIR)/$(SKILL_NAME)

.PHONY: install-skill reinstall-skill restart-codex refresh-codex show-skill-paths

install-skill:
	$(PYTHON) scripts/install_skill.py --source "$(SKILL_SRC)" --destination "$(SKILL_DEST)"

reinstall-skill:
	$(PYTHON) scripts/install_skill.py --source "$(SKILL_SRC)" --destination "$(SKILL_DEST)" --replace

restart-codex:
	@osascript -e 'tell application "Codex" to quit' 2>/dev/null || true
	@sleep 1
	codex app

refresh-codex: reinstall-skill restart-codex

show-skill-paths:
	@printf 'Source:      %s\n' "$(CURDIR)/$(SKILL_SRC)"
	@printf 'Destination: %s\n' "$(SKILL_DEST)"
