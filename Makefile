# The w0ts sites on this Mac: thin calls to builder/w0ts_site.py (docs/site-builder.md).
#
#   make serve                              every local site on http://127.0.0.1:8090/<prefix>/ (preview builds, cached)
#   make serve ONLY=multitone,dn2-wishes    only these sites
#   make rebuild [ONLY=...]                 build the sites again (all, or ONLY's), then serve
#   make build REPO=../multitone OUT=DIR    one site's full build into DIR (add PREVIEW=1 for a preview)
#   make check                              every local site's site.json, sources and marks
#   make list                               the sites serve finds, and the projects with no local site
#
# PORT=8090 by default (8766 is Optimist's and is refused). SITES="dn2-wishes=PATH ..." points a site at another
# checkout (a worktree). CACHE=~/.cache/w0ts-local by default.
PY ?= python3
SITE := $(PY) $(CURDIR)/builder/w0ts_site.py
PORT ?= 8090
CACHE ?= $(HOME)/.cache/w0ts-local
SERVE_ARGS = --port $(PORT) --cache $(CACHE) $(if $(ONLY),--only $(ONLY)) $(foreach s,$(SITES),--repo $(s))

.PHONY: serve rebuild build check list

serve:
	$(SITE) serve $(SERVE_ARGS)

rebuild:
	$(SITE) serve $(SERVE_ARGS) --rebuild $(ONLY)

build:
	@test -n "$(REPO)" -a -n "$(OUT)" || { echo "usage: make build REPO=PATH OUT=DIR [PREVIEW=1]"; exit 2; }
	$(SITE) build $(REPO) $(OUT) --replace $(if $(PREVIEW),--preview)

check:
	$(SITE) check $(foreach s,$(SITES),--repo $(s))

list:
	$(SITE) serve $(SERVE_ARGS) --list
