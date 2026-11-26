# One site builder for the w0ts sites (design, stage 1)

Status: **design only, waiting for the User's approval.** No repository has been migrated and no builder code exists yet.
The User, 2026-11-26: "they all should have the same site builder really. no reason to make them different right?"

The goal: one builder (`w0ts-site`) that every repo's Pages workflow runs, reading one manifest per repo
(`site.toml`). The same tool serves every site locally under its Pages prefix (`w0ts-site serve`), for the User's
browser tests on 127.0.0.1.

## 1. What the sites do today

All facts below were read from the repos on 2026-11-26. The four built sites were built that day into a scratch folder
with their own builders (preview modes), and the repos were left clean.

| Site (prefix) | Repo, branch | Pages source | Builder today | Output (preview build) |
|---|---|---|---|---|
| `/` hub | w0ts.github.io, main | legacy, branch root | none: index.html, projects.json, .nojekyll as they are | 3 files |
| `/dn2-wishes/` Wishes | dn2-wishes, main (live: origin/main, older) | workflow wishes-pages.yml | `scripts/make_site.sh OUT [--preview]` | 342 files, 2.1 MB (no DNX, no firmware) |
| `/multitone/` | multitone, worktree `worktrees/manager` (branch claude/manager) | **none yet**: GitHub says 404, main is a skeleton | `scripts/make_site.sh OUT [--no-dnx]` | 21 files, 328 KB (`--no-dnx`) |
| `/jank/` | jank, main | workflow pages.yml | `make page` (committed page/), then `scripts/site_tree.py OUT [--no-firmware]` | 31 files, 1.5 MB (`--no-firmware`) |
| `/optimist/` | optimist, main | workflow pages.yml | `web/make_site.py --flavours ... --releases DIR` (CI) / `--local VER OUT` | 103 files, 5.4 MB (`--local`) |
| `/claude-code-voice/` | claude-code-voice, main | workflow pages.yml | none: uploads `site/` | site/ |
| `/VCVRack-Holon.ist/` | VCVRack-Holon.ist, main | workflow pages.yml | none: uploads `site/` | site/ |
| `/site-style/` | site-style (**no local clone**) | legacy, branch root | none: common.css, switcher.js | 2 files |

Not local (no repo under ~/GitHub, so neither built nor served): Grids-for-Max-for-Live, Launchpad95, Launchpad_Pro95,
Track-Kommander (`Track-Kommander-Plus` is a different repo, with no Pages).

Per-site details:

- **Wishes** (make_site.sh): it copies tools/web pages and assets. It runs Multitone's `make_components.sh` into `mt/`
  (from the `third_party/multitone` submodule, with its DNX when present). `make_manager.py` builds manager.html,
  using Multitone's `make_page.py` and `vendor_samples.py`. `make_controller.py` writes the 5 controller pages,
  `presets_zip.py` writes `presets/*.zip`, and `make_about.py` turns `about.md` into about.html, which is copied to
  index.html. It also copies the `wishes/` bundle (required on Pages, optional with `--preview`), and writes the
  local-test marker in preview. CI first runs `web_bundle.py --check-site wishes`.
  - The submodule is **not initialized** in the local checkout, so make_site.sh refuses to run there. A read-only
    staging tree worked: symlinks to the repo, `scripts/` copied, and `third_party/multitone` exported from
    ~/GitHub/multitone at the pinned commit 53730758.
  - The live site is built from origin/main (the public line), whose make_site.sh is older: it has no Multitone
    manager.
- **Multitone**: about.html is copied to index.html. It copies installer/protocol pages, multitone.json and .css, and
  builds manager.html with `make_page.py`: `<!-- include:NAME -->` in the template is filled from the
  `<!-- shared:NAME -->` parts. The shared components come from `make_components.sh` (`multitone-*.js`,
  `manager/*.js`, and `manager/dnx/` through `build_dnx.sh`, which needs node and tsc and runs `npm ci` the first
  time). **Wishes embeds the same components**, so they are the one real cross-repo dependency.
- **Jank**: `make page` expands `<!--@include ui/FILE-->` (inline_ui.py) into the **committed** `page/*.html`; the
  firmware embeds page/jank.html, so page/ stays committed. site_tree.py copies the four pages (jank.html is
  published as device.html, with the switcher `<script>` added before `</head>`), img/ and .nojekyll, and
  `firmware/` from the GitHub releases through `gh` (network and token).
- **Optimist**: make_site.py (~650 lines) generates nearly everything: the installer with inlined modules and
  site.json, the editor, the builder (with `export_builder_web.py`), the manual, the SD-card page, the landing page,
  privacy, icons, manifest and the notices. It fills its own marks `/*OPTIMIST-CSS*/`, `<!--OPTIMIST-HEADER-->` and
  `<!--TITLE-ICON-->`, and adds the switcher. CI first builds a package and a wasm simulator per flavour (LLVM
  toolchain, emsdk), downloads the releases (`gh`), and builds the latest release's sims from its tag. The local
  `make web` serves the `--local` site on port 8766; that port stays Optimist's.

## 2. Shared vs truly per repo

Shared, and today written N times:

- **Copy pages and assets** into OUT (make_site.sh's `cp` lines, site_tree.py's PAGES dict, Optimist's `shutil.copy`
  lists, two `upload site/` workflows).
- **About = index**: Wishes and Multitone copy about.html to index.html; Optimist writes its own landing page.
- **Site-style links**: every page links `https://w0ts.github.io/site-style/common.css` and `switcher.js`, hand-written
  in each source page, except where Jank (device.html) and Optimist inject the switcher.
- **The w0ts header**: `<header class="site"><div class="titlebar"><h1><a href="https://w0ts.github.io/">w0ts</a> / NAME`
  plus a `<nav class="site">` of the site's pages. It is **hand-copied into 12 source pages** (Wishes 5, Jank 3,
  Multitone 4), plus Wishes' make_about.py, with small drifts: Jank puts `.sep` separators between its links, the
  others do not. Optimist generates its own.
- **Include marks**: three syntaxes doing the same job. Jank uses `<!--@include PATH-->`. Multitone uses
  `<!-- include:NAME -->` with `<!-- shared:NAME -->` parts. Optimist uses `/*OPTIMIST-CSS*/` and
  `<!--OPTIMIST-HEADER-->`.
- **.nojekyll**: Jank and Optimist write it; Wishes and Multitone do not. Under a workflow deploy it does not matter.
- **The Pages workflow** itself: checkout, setup-python, build into `_site`, upload, deploy.

Truly per repo (these stay the repo's own code, run as steps of its manifest):

- Jank: `firmware/` from the releases (gh, network).
- Optimist: packages, wasm sims, release downloads (toolchain, emsdk, gh, long), and its page generators
  (installer inlining, editor, builder data, manual, SD card, landing).
- Wishes: the `wishes/` build bundle and its check-site gate, presets zips, About from Markdown, the controller pages,
  and the manager page assembly (make_manager.py).
- Multitone: DNX (node and tsc), and the components set that Wishes embeds.

## 3. The proposal

### 3.1 Where it lives

**Recommended: the site-style repo (w0ts/site-style), as one stdlib file `builder/w0ts_site.py`.** site-style is
already the "shared by every page" repo, and the builder's main shared job (header, switcher, style links) is its
markup.

- A local clone at ~/GitHub/site-style (none exists today) also gives `serve` a local copy of common.css and
  switcher.js.
- Caveat: site-style is deployed as legacy Pages from the branch root, so the builder file would also be public at
  /site-style/builder/w0ts_site.py. That is harmless, because the repo is public. Later, site-style can deploy only
  its css and js through the builder itself.

Alternatives:
- **The hub repo**: already cloned locally, but it mixes tooling with the root page, and it is also legacy Pages, so
  everything in it is published (this file too, once pushed).
- **A copy vendored into each repo**: no cross-repo checkout in CI, but N copies drift, which is exactly today's
  problem.

How each workflow gets it, pinned to a tag so a builder change never breaks a site's deploy unasked:

```yaml
- uses: actions/checkout@v5
  with: { repository: w0ts/site-style, ref: builder-v1, path: .w0ts-site }
- run: python3 .w0ts-site/builder/w0ts_site.py build . _site
```

Locally it runs as `python3 ~/GitHub/site-style/builder/w0ts_site.py` (an alias `w0ts-site`), from the clone's HEAD.

It needs **Python 3.11 or newer** for `tomllib`. CI uses 3.12 and Homebrew's python3 is 3.15; macOS's
/usr/bin/python3 (3.9) would not do. If 3.9 must work, the manifest becomes `site.json`, with the same keys.

### 3.2 The CLI

```
w0ts-site build REPO OUT [--preview] [--with gh,network,long]
w0ts-site serve [--only a,b] [--port 8090] [--rebuild [site...]] [--list] [--cache DIR]
w0ts-site check REPO            # the manifest is valid, every source exists, the marks are filled exactly once
```

- `build` runs the manifest in order into OUT (emptied first).
  - Steps may write only to `$OUT` and `$WORK` (a temporary folder the builder makes and removes), never to the repo.
  - Every failure stops the build: nothing is half-laid-out, as every builder does today.
- `--preview` skips each step that needs network, gh or a long build, unless `--with` names it, or the step gives a
  `preview` command instead. Required inputs that a preview may lack (Wishes' `wishes/`) become optional.
- `serve` builds each site with `--preview` into `~/.cache/w0ts-local/<prefix>` (only when it is missing, or when
  `--rebuild` names it). It then serves all of them on one port, as described in 3.5.

### 3.3 The manifest (`site.toml`, at each repo's root)

```toml
[site]
name   = "Jank"               # the title bar's "w0ts / NAME"
prefix = "jank"               # https://w0ts.github.io/<prefix>/ ("" = the root)
index  = "about.html"         # optional: index.html is a copy of this page
accent = "#9770c6"            # optional, for a generated header

[[copy]]                      # files, globs or folders ("dir/") into OUT, as they are
from = ["site/multitone.json", "site/multitone.css"]
to   = ""                     # a folder in OUT ("" = its root)
live = false                  # serve: true = served straight from the repo (edits show on reload; no build)

[[page]]                      # one HTML page through the shared filters
from     = "page/jank.html"
to       = "device.html"
include  = true               # <!--@include PATH--> and <!--@include PATH#NAME--> (NAME = a <!-- shared:NAME --> part)
switcher = true               # add the switcher <script> before </head> if the page lacks it
header   = false              # phase 2: fill <!--w0ts:header--> from [nav] (see 3.6)

[[use]]                       # a group from another repo's manifest (a submodule), e.g. Multitone's components
from  = "third_party/multitone"
group = "components"
to    = "mt/"

[[step]]                      # the repo's own command; cwd = the repo; env OUT, WORK, PREVIEW (0/1), REPO
run     = "python3 scripts/presets_zip.py $OUT/presets"
needs   = []                  # any of: network, gh, node, toolchain, emcc, long
preview = "skip"              # "run" (default when needs is empty), "skip", or another command

[[check]]                     # a command that must pass before the build (CI and preview alike, unless needs say otherwise)
run = "make -q page"
why = "page/ is committed (the firmware embeds page/jank.html): it must be up to date"
```

Groups: `[group.NAME]` holds its own `copy`, `page` and `step` lists. Another repo's manifest pulls it in with `[[use]]`.

### 3.4 The draft manifests (not written into the repos)

They reproduce today's outputs by running the same commands and copies. Where a step is a whole page generator
(Optimist), it stays one step.

**w0ts.github.io** (the hub stays legacy Pages; the manifest is only for `serve`):
```toml
[site]
name = "w0ts"
prefix = ""
[[copy]]
from = ["index.html", "projects.json", ".nojekyll"]
live = true
```

**claude-code-voice** (and **VCVRack-Holon.ist** the same, with prefix `VCVRack-Holon.ist`):
```toml
[site]
name = "Claude Voice"
prefix = "claude-code-voice"
[[copy]]
from = "site/"
live = true
```

**multitone** (make_site.sh + make_components.sh + make_page.py):
```toml
[site]
name = "Multitone"
prefix = "multitone"
index = "about.html"
[[page]]
from = "site/about.html"
[[copy]]
from = ["site/installer.html", "site/protocol.html", "site/multitone.json", "site/multitone.css"]
[[page]]                      # make_page.py's marks become the builder's include (#NAME parts); see the Multitone migration
from = "site/manager.html"
include = true
[[use]]
from = "."
group = "components"
to = ""

[group.components]            # what Wishes embeds too (docs/embedding.md)
[[group.components.copy]]
from = ["site/multitone-midi.js", "site/multitone-fw.js", "site/multitone-manager.js", "site/multitone-flash.js",
        "site/multitone-install.js", "site/install-worker.js"]
[[group.components.copy]]
from = "site/manager/*.js"
to = "manager/"
[[group.components.step]]
run = "bash scripts/build_dnx.sh $OUT/manager/dnx"
needs = ["node"]              # npm ci the first time: network
preview = "run"               # skipped with a note when node or the DNX submodule is missing (today's --no-dnx)
```

**dn2-wishes** (make_site.sh):
```toml
[site]
name = "Wishes"
prefix = "dn2-wishes"
index = "about.html"
[[check]]
run = "python3 scripts/web_bundle.py --check-site wishes"
preview = "skip"              # CI only, as wishes-pages.yml does today
[[copy]]
from = ["tools/web/builder-worker.js", "tools/web/wishes-verdict.js", "tools/web/wishes.css", "tools/web/builder.html",
        "tools/web/samples.html", "tools/web/help.html", "tools/web/presets.html", "tools/web/manifest.webmanifest",
        "LICENSE", "THIRD-PARTY.md"]
[[copy]]
from = "tools/web/icons/wishes-*.png"
to = "icons/"
[[copy]]
from = "docs/img/icons/*.png"
to = "about-icons/"
[[use]]
from = "third_party/multitone"
group = "components"
to = "mt/"
[[copy]]
from = "third_party/multitone/site/multitone.json"
to = "mt/"
[[step]]
run = "python3 scripts/make_manager.py $OUT/manager.html"
[[step]]
run = "python3 scripts/make_controller.py $OUT"
[[step]]
run = "python3 scripts/presets_zip.py $OUT/presets"
[[step]]
run = "python3 scripts/make_about.py tools/web/about.md $OUT/about.html about-icons/"
[[copy]]
from = "wishes/"
to = "wishes/"
required = "release"          # missing in a preview: the builder says "No release published yet"
[[step]]                      # make_site.sh's last block, moved into a small script of its own
run = "python3 scripts/site_localtest.py $OUT"   # refuses a --local-test bundle unless PREVIEW=1, then writes the marker
```

**jank** (`make page` + site_tree.py):
```toml
[site]
name = "Jank"
prefix = "jank"
[[check]]
run = "make -q page"
why = "page/ is committed (the firmware embeds page/jank.html); make page is the repo's own dev step"
[[page]]
from = "page/index.html"
[[page]]
from = "page/install.html"
[[page]]
from = "page/build.html"
[[page]]
from = "page/jank.html"
to = "device.html"
switcher = true
[[copy]]
from = ["page/img/", ".nojekyll"]   # (or [site] nojekyll = true)
[[step]]
run = "python3 -I scripts/site_tree.py --firmware-only $OUT"   # a new flag: only firmware/ and its index.json
needs = ["gh", "network"]
preview = "skip"
```

**optimist** (pages.yml + make_site.py):
```toml
[site]
name = "Optimist"
prefix = "optimist"
[[step]]                      # CI: the packages, sims and releases stay in pages.yml before the build (toolchain, emsdk, gh)
run = "python3 web/make_site.py --flavours web/flavours.json \"$(tr -d '[:space:]' < VERSION)\" $OUT --releases releases"
needs = ["toolchain", "emcc", "gh", "long"]
preview = "python3 web/make_site.py --local \"$(tr -d '[:space:]' < VERSION)\" $OUT"
[[copy]]
from = ".nojekyll"            # today: `touch site/.nojekyll` in pages.yml
```
For Optimist, phase 1 gives one shared CLI, `serve`, and the shared workflow shape. Its page generation stays its
own, because it is the site.

**Differences in output against today's builders (phase 1).** The acceptance test of every migration is `diff -r` of
today's output against `w0ts-site build`'s output, on the same commit.
- Wishes and Multitone gain `.nojekyll` (harmless under a workflow deploy). No other file is meant to differ.
- Jank: site_tree.py needs a `--firmware-only` flag, or its firmware part moves into a script of its own. The pages
  part moves into the manifest.
- Multitone: if make_page.py's `<!-- include:NAME -->` / `/* include:style */` marks move to the builder's
  `<!--@include site/parts/wishes-samples.html#NAME-->`, manager.html must come out byte-identical (diff it). Wishes'
  make_manager.py imports Multitone's make_page.py today, so it keeps working only while that file stays, or it moves
  to the builder in the same change.
- Wishes preview: the DNX tabs are missing when the submodule's DNX is empty (as today).

### 3.5 `w0ts-site serve`

- **Sites.** The sites are read from the hub's projects.json. The repo for each site defaults to `~/GitHub/<repo>`.
  An untracked `~/.config/w0ts-site/sites.toml` overrides it; for example, multitone points to
  `~/GitHub/multitone/worktrees/manager`, where the newest site is. A site without a local repo or without
  `site.toml` is listed as "not local".
- **Building.** Each site is built with `--preview` into `~/.cache/w0ts-local/<prefix>`. `live` copies are served
  straight from the repo. Nothing is ever written into a repo.
  - If a `[[use]]` submodule is empty (dn2-wishes today), `serve` stages a read-only tree in the cache: symlinks to
    the repo, its `scripts/` copied (its Python resolves `__file__`), and the submodule exported from the local repo
    at the pinned commit (`git archive`). This was tested on 2026-11-26 and built Wishes' preview.
- **Serving.** One `ThreadingHTTPServer` on **127.0.0.1:8090**, each site under `/<prefix>/`.
  - It refuses **8766** (Optimist's `make web`), and any port already answering on 127.0.0.1 or ::1.
  - No TLS: localhost is a secure context, so Web MIDI and SysEx work.
  - It sends `Cache-Control: no-cache`.
  - MIME types: `.js`/`.mjs` text/javascript, `.wasm` application/wasm, `.json` application/json, `.webmanifest`
    application/manifest+json, `.css`, `.svg`, `.syx`/`.fwsc` application/octet-stream.
- **Rewriting.** In the HTML, JS, CSS, JSON and webmanifest it serves, `https://w0ts.github.io/<prefix>/` becomes
  `/<prefix>/` for every prefix it serves; other prefixes keep their web URL.
  - site-style keeps `https://w0ts.github.io/site-style/` unless ~/GitHub/site-style exists. Then it is served at
    `/site-style/`, and switcher.js's own `https://w0ts.github.io/projects.json` and HOME are rewritten too, so the
    project switcher stays local.
  - Without the clone, the switcher's links go to the live sites.

### 3.6 Phase 2 (optional, changes output): one generated header

Each site's `[nav]` (the page list) fills `<!--w0ts:header-->`: titlebar, nav, `aria-current` and GitHub link. The
style and switcher `<link>`/`<script>` would come from `<!--w0ts:head-->`. This removes the 12 hand-copied navs and
their drift (Jank's `.sep` separators against the others). Its output differs on purpose, so each site's owner looks
at it first.

## 4. Migration (only after the User approves the design)

Order: the builder first (in site-style, tag `builder-v1`), then the simple sites, then the four built ones, each
proven by `diff -r` against its current builder on the same commit.

1. **site-style** (this session, after approval): `builder/w0ts_site.py`, `build`, `check` and `serve`, plus tests;
   tag `builder-v1`. The User clones it to ~/GitHub/site-style.
2. **w0ts.github.io, claude-code-voice, VCVRack-Holon.ist** (this session): add `site.toml`. The two workflows change
   their "upload site/" to `w0ts_site.py build . _site`. The hub stays legacy Pages.

Briefs for the owning sessions (each: write `site.toml`, prove `diff -r` identical, switch the Pages workflow, keep
the old builder until one deploy has passed, then remove it; never push without the User; one-line Bash):

- **multitone** (whoever owns `worktrees/manager`): write `site.toml` with the `components` group. Either keep
  make_page.py as a step, or move its marks to the builder's `#NAME` include, with a byte-identical manager.html.
  Add a Pages workflow (there is none: `/multitone/` is not live yet). build_dnx.sh writes its temporary tsconfig into
  the repo (git-ignored); move it to `$WORK`. Tell the Wishes session if make_page.py moves.
- **dn2-wishes**: write `site.toml` (the draft above). Move make_site.sh's local-test block to
  `scripts/site_localtest.py`. wishes-pages.yml runs `web_bundle.py --check-site wishes` as a `[[check]]`, then
  `w0ts_site.py build`. Do it on main, then on the public line (origin/main, whose make_site.sh is older), per the
  repo's rules. Consider `git submodule update --init --recursive third_party/multitone` locally, so `serve` needs no
  staging.
- **jank**: write `site.toml` (the draft above). Add `--firmware-only` to site_tree.py, or move its firmware part to
  its own script. pages.yml keeps `GH_TOKEN` for that step. `make page` stays the dev step and becomes a `[[check]]`.
- **optimist**: write `site.toml` (the draft above). pages.yml keeps its toolchain, sims and releases steps, then calls
  `w0ts_site.py build` instead of `make_site.py` plus `touch .nojekyll`. `make web` stays as it is, on 8766, for its
  sim workflow. `w0ts-site serve` shows Optimist under /optimist/ on 8090.

## 5. Questions for the User

1. Where the builder lives: site-style (recommended), the hub, or vendored copies.
2. Phase 2's generated header: yes, later, or no.
3. Manifest format: `site.toml` (Python 3.11 or newer) or `site.json` (3.9 too).
4. Multitone: which branch or worktree is the site (today `claude/manager`), and should `/multitone/` get a Pages
   workflow now.
