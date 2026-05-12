CODEX_HOME ?= $(HOME)/.codex
SKILL_NAME := arcane-forge-game-agent
SKILL_SRC := skills/$(SKILL_NAME)
SKILL_DEST := $(CODEX_HOME)/skills/$(SKILL_NAME)

.PHONY: install-skill reinstall-skill show-skill-paths

install-skill:
	mkdir -p "$(CODEX_HOME)/skills"
	cp -R "$(SKILL_SRC)" "$(CODEX_HOME)/skills/"

reinstall-skill:
	rm -rf "$(SKILL_DEST)"
	$(MAKE) install-skill

show-skill-paths:
	@printf 'Source:      %s\n' "$(CURDIR)/$(SKILL_SRC)"
	@printf 'Destination: %s\n' "$(SKILL_DEST)"
