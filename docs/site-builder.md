# One site builder for the w0ts sites

Status: **built, 2026-11-26** (stage 1 design: commit fa1c938; the User approved it with the decisions in section 3).
The User, 2026-11-26: "they all should have the same site builder really. no reason to make them different right?"

One builder (`builder/w0ts_site.py` in this repo) that every repo's Pages workflow runs, reading one manifest per
repo (`site.json`). The same tool serves every site locally under its Pages prefix (`make serve`), for the User's
browser tests on 127.0.0.1. Sections 1 and 2 are the survey the design started from (before the migration).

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

## 3. What was built (the User's decisions, 2026-11-26)

1. **Where:** "we already have a w0ts central repo. there." The builder is `builder/w0ts_site.py` in this hub repo
   (w0ts/w0ts.github.io): one file, Python 3.9 or newer, stdlib only. Its one header template is `builder/header.html`;
   its tests are `builder/test_w0ts_site.py` (`python3 -m unittest discover -s builder`). site-style stays the CSS repo
   (common.css, switcher.js). The hub stays legacy Pages, so these files are public too (harmless: the repo is public).
2. **The header:** the builder generates the w0ts header, the nav and the project switcher from the start, from the
   one template, projects.json and each repo's manifest (its `nav`). No hand-copied headers any more.
3. **Manifest:** `site.json` at each repo's root (JSON, so Python 3.9 works too).
4. **Multitone:** `claude/manager` merged into Multitone's main, with a Pages workflow through the builder.

Every Pages workflow checks this repo out at `main` (the User, 2026-11-26: "we take it from main ... keep something
simple"):

```yaml
- uses: actions/checkout@v5
  with: { repository: w0ts/w0ts.github.io, ref: main, path: .w0ts-site }
- run: python3 .w0ts-site/builder/w0ts_site.py build . _site
```

On this Mac the builder is this checkout as it is on disk: `make` runs `builder/w0ts_site.py` from here, with no
fetch and no ref. A builder change reaches the sites' next deploys once it is on GitHub's main.

### 3.1 The commands

On this Mac, from this repo (thin calls to the builder, `Makefile`):

```
make serve                              every local site on http://127.0.0.1:8090/<prefix>/, built afresh at every start
make serve ONLY=multitone,dn2-wishes    only these
make build REPO=../multitone OUT=DIR    one site's full build (PREVIEW=1 for a preview)
make check                              every local site's site.json, sources and marks
make list                               the sites serve finds, and the projects with no local site
```

`SITES="dn2-wishes=PATH ..."` points a site at another checkout (a worktree). The builder itself:

```
w0ts_site.py build REPO OUT [--preview] [--with TAG,...] [--without TAG,...] [--replace]
w0ts_site.py check [REPO ...]
w0ts_site.py serve [--only P,...] [--port 8090] [--list] [--cache ~/.cache/w0ts-local] [--repo P=PATH]
```

- `build` runs the manifest's `checks`, then its `build` actions in order, in a temporary folder beside OUT; then it
  fills the marks, writes index.html and .nojekyll, and only then moves the result to OUT. Every failure stops it with
  nothing laid out. A step may write only to `$OUT` and `$WORK`; the builder warns when the repository's `git status`
  changed during the build.
- `--preview` skips each step whose `needs` hold network, gh, toolchain, emcc or long (one line says so), unless
  `--with` names them or the step gives a `preview` command; `"optional": "preview"` sources may be missing. Steps that
  need node run when node is on the PATH; `--without node` skips them (Multitone's `--no-dnx`).
- `serve` finds the sites (every `../*/site.json` beside the hub, `~/.config/w0ts-site/sites.json`
  `{"prefix": "path"}`, `--repo`), builds each afresh with `--preview` from its local checkout as it is on disk, at every start (the User, 2026-11-26:
  "why would cache stuff that is local?"; after an edit, Ctrl-C and `make serve` again; a site whose build fails is not
  served, never an older build), and serves them all on 127.0.0.1 under their prefix: `Cache-Control: no-cache`, the MIME types of .js/.mjs
  (text/javascript), .wasm, .json, .webmanifest and the rest. It refuses port 8766 (Optimist's `make web`) and any
  port already answering. In HTML, JS, CSS, JSON and webmanifest, `https://w0ts.github.io/<prefix>/` becomes
  `/<prefix>/` for every prefix it serves (the hub's files too); other prefixes keep their web URL. site-style is
  served from `~/GitHub/site-style` when that clone exists (then the switcher's projects.json is local too), else from
  the web. The hub is `live`: its files are served straight from this repo.

### 3.2 site.json

```json
{
  "site": {"name": "Multitone", "prefix": "multitone", "repo": "https://github.com/w0ts/multitone",
           "index": "about.html", "nojekyll": true},
  "nav": [{"href": "about.html", "label": "About"}, {"href": "webapp/manual/", "label": "Manual", "match": ["webapp/manual/*.html"]}],
  "checks": [{"run": "...", "why": "...", "preview": "skip"}],
  "build": [
    {"copy": ["site/a.html", "site/b.css"], "to": ""},
    {"copy": "site/manager/*.js", "to": "manager/"},
    {"copy": "page/img/", "to": "img/"},
    {"copy": "page/jank.html", "as": "device.html", "switcher": true},
    {"copy": "wishes/", "to": "wishes/", "optional": "preview"},
    {"run": "python3 scripts/x.py \"$OUT\"", "needs": ["gh", "network"], "preview": "skip | run | another command",
     "requires": ["third_party/DNX/package.json"]},
    {"use": "third_party/multitone", "group": "components", "to": "mt/"}
  ],
  "groups": {"components": ["...actions, run in the repo that holds them..."]},
  "live": false
}
```

- `nav`: the site's tabs. `href` is a path from the site's root (`""` the root, `dir/` a folder, `#frag` kept); the
  builder writes it relative to each page. A tab is current on the page its href names, or on the pages its `match`
  globs name. `label` is HTML (Optimist's Editor tab carries its icon).
- Steps run in their repo with `OUT` (the group's target), `SITE_OUT`, `WORK`, `REPO`, `PREVIEW` (0/1) and `W0TS_SITE`
  (the builder's path) in the environment.
- A repo's own generator stays a step (Optimist's make_site.py, Wishes' make_manager/make_controller/make_about,
  Multitone's make_page.py, Jank's firmware).

### 3.3 The header marks

A page writes `<!--w0ts:header-->` where its header goes and `<!--w0ts:switcher-->` where the switcher's script goes
(a page with a header and no switcher mark gets the script before `</head>`). The builder fills every `.html` in OUT
that holds a mark, from `builder/header.html`: `w0ts / NAME` (or the mark's `title="..."`), the tabs, the GitHub link
(`site.repo`, else projects.json, else github.com/w0ts/PREFIX); a site with no tabs gets the title bar's GitHub link
(`nav.site.on-bar`). A page may give two slots: `<!--w0ts:header title="T"--><!--w0ts:title-after-->HTML
<!--w0ts:nav-after-->HTML<!--/w0ts:header-->` (Optimist: its dinghy and the App Store badges). A doubled, unknown or
unfilled mark stops the build. Jank's Device page keeps its own header (the firmware embeds the same file).

### 3.4 The repos (2026-11-26)

Each was proven by `diff -r` of its old builder's output against the builder's, on the same commit: only the header
and nav markup differ, plus the new .nojekyll.

| Repo | Where | Result of the diff |
|---|---|---|
| w0ts.github.io | main | `live`, no build (legacy Pages) |
| multitone | main (claude/manager merged), pages.yml new | identical but .nojekyll (its pages carried the canonical header) |
| claude-code-voice, VCVRack-Holon.ist | main, pages.yml through the builder | the header on one line instead of four, .nojekyll |
| dn2-wishes | branch claude/site-json (its session merges) | identical but .nojekyll; the submodule moves to Multitone's main (site.json's group) |
| jank | branch claude/site-json | 3 pages' header: no `.sep` separators, the GitHub link's title; device.html identical |
| optimist | branch claude/site-json | 15 pages' header: the shared markup (no `.sep`, aria-label "Optimist pages"), links relative to each page; .nojekyll |

Before a repo's first Pages run through a workflow, its Pages source must be "GitHub Actions" (Settings > Pages).

## 4. Later

- site-style: a local clone at ~/GitHub/site-style makes `serve` fully local (common.css, switcher.js, projects.json).
- Multitone is not in projects.json yet, so the project switcher does not list it; `serve` finds it by its site.json.
- Optimist run alone (`make web`, `make site`) keeps its own header; under the builder (`W0TS_SITE`) it gives the mark.
- The old builders (Wishes' and Multitone's make_site.sh, Jank's site_tree.py pages part) are thin or kept until one
  deploy through the builder has passed; then they can go.
