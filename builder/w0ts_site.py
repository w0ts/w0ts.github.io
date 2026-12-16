#!/usr/bin/env python3
"""w0ts_site: the one site builder of the w0ts sites (docs/site-builder.md). Python 3.9 or newer, stdlib only.

  w0ts_site.py build REPO OUT [--preview] [--with TAG,...] [--without TAG,...] [--replace]
  w0ts_site.py check [REPO ...]          (no REPO: every site serve finds)
  w0ts_site.py serve [--only P,...] [--port 8090] [--list] [--cache DIR] [--repo P=PATH ...]

build lays REPO's site out in OUT from REPO/site.json: its "build" actions in order (copy, run, use), then the w0ts
header, nav and project switcher filled into every page that marks them (<!--w0ts:header-->, <!--w0ts:switcher-->,
from builder/header.html and the site's "nav"), then index.html and .nojekyll. It lays out in a temporary folder and
moves the result to OUT only when everything passed; a step may write only to $OUT and $WORK.
--preview skips the steps that need network, gh, toolchain, emcc or long (unless --with names them, or the step gives
a "preview" command), and lets "optional": "preview" sources be missing. --without skips steps needing a tag.

serve builds each site afresh with --preview from its local checkout, as it is on disk, at every start (a site whose
build fails is not served: no older build is shown), and serves them all
on 127.0.0.1 under their Pages prefix, with https://w0ts.github.io/<prefix>/ rewritten to /<prefix>/ for every
prefix it serves. Sites: every ../*/site.json beside this hub, ~/.config/w0ts-site/sites.json ({"prefix": "path"})
and --repo P=PATH. Port 8766 is Optimist's and is always refused.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import fnmatch
import functools
import http.server
import json
import os
import posixpath
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

HUB = Path(__file__).resolve().parent.parent
TEMPLATE = HUB / "builder" / "header.html"
PROJECTS = HUB / "projects.json"
TAGS = {"network", "gh", "node", "toolchain", "emcc", "long"}
PREVIEW_SKIPS = {"network", "gh", "toolchain", "emcc", "long"}
RESERVED_PORTS = {8766: "Optimist's make web"}
CONFIG = Path.home() / ".config" / "w0ts-site" / "sites.json"
DEFAULT_CACHE = Path.home() / ".cache" / "w0ts-local"
SITE_STYLE = HUB.parent / "site-style"
BUILD_WORKERS = 6       # sites serve builds at once (each a process)
PROGRESS_SECONDS = 10   # while sites build, a line this often for each one still building

KEYS = {"site": {"site", "nav", "checks", "build", "groups", "live"},
        "site.site": {"name", "prefix", "repo", "index", "nojekyll"},
        "nav": {"href", "label", "match"},
        "copy": {"copy", "to", "as", "optional", "switcher", "why"},
        "run": {"run", "needs", "preview", "requires", "why"},
        "use": {"use", "group", "to", "why"}}
HEADER_RE = re.compile(r'<!--w0ts:header((?:\s+[a-z-]+="[^"<>]*")*)\s*-->')
HEADER_END = "<!--/w0ts:header-->"
SLOT_RE = re.compile(r"<!--w0ts:(title-after|nav-after)-->")
SWITCHER_MARK = "<!--w0ts:switcher-->"
SWITCHER_URL = "https://w0ts.github.io/site-style/switcher.js"


class SiteError(Exception):
    """a manifest, a source or a step that is not right: the build stops, nothing is laid out"""


def say(msg: str) -> None:
    print(f"w0ts-site: {msg}", file=sys.stderr, flush=True)


# ---- the manifest -------------------------------------------------------------------------------------------------

def unknown(obj: dict, kind: str, where: str) -> None:
    extra = set(obj) - KEYS[kind]
    if extra:
        raise SiteError(f"{where}: unknown key(s) {', '.join(sorted(extra))} (known: {', '.join(sorted(KEYS[kind]))})")


def action_kind(act: dict, where: str) -> str:
    kinds = [k for k in ("copy", "run", "use") if k in act]
    if len(kinds) != 1:
        raise SiteError(f"{where}: an action has exactly one of copy, run, use: {json.dumps(act)[:120]}")
    unknown(act, kinds[0], where)
    for tag in act.get("needs", []):
        if tag not in TAGS:
            raise SiteError(f"{where}: unknown need {tag!r} (known: {', '.join(sorted(TAGS))})")
    return kinds[0]


def load_manifest(repo: Path) -> dict:
    path = repo / "site.json"
    if not path.is_file():
        raise SiteError(f"{repo}: no site.json")
    try:
        man = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise SiteError(f"{path}: {e}") from None
    unknown(man, "site", str(path))
    site = man.get("site")
    if not isinstance(site, dict) or "prefix" not in site:
        raise SiteError(f"{path}: needs \"site\": {{\"name\", \"prefix\"}}")
    unknown(site, "site.site", f"{path} site")
    for entry in man.get("nav", []):
        unknown(entry, "nav", f"{path} nav")
        if "href" not in entry or "label" not in entry:
            raise SiteError(f"{path}: a nav entry needs href and label")
    for i, act in enumerate(man.get("build", []) + man.get("checks", [])):
        action_kind(act, f"{path} action {i + 1}")
    for name, acts in man.get("groups", {}).items():
        for i, act in enumerate(acts):
            action_kind(act, f"{path} group {name} action {i + 1}")
    return man


def projects() -> list:
    try:
        return json.loads(PROJECTS.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SiteError(f"{PROJECTS}: {e}") from None


def site_repo_url(site: dict) -> str:
    if site.get("repo"):
        return site["repo"]
    for p in projects():
        if p.get("url", "").rstrip("/") == f"https://w0ts.github.io/{site['prefix']}".rstrip("/"):
            return p["repo"]
    return f"https://github.com/w0ts/{site['prefix']}"


def inside(repo: Path, rel: str, where: str) -> Path:
    if not rel or rel.startswith("/") or ".." in Path(rel).parts:
        raise SiteError(f"{where}: {rel!r} must be a path inside the repository")
    return repo / rel


# ---- the header ---------------------------------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def template() -> dict:
    parts, name = {}, None
    for line in TEMPLATE.read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"<!--part:([a-z-]+)-->", line.strip())
        if m:
            name = m.group(1)
            parts[name] = []
        elif name:
            parts[name].append(line)
    return {k: "\n".join(v).strip("\n") for k, v in parts.items()}


def fill(text: str, **fields: str) -> str:
    return re.sub(r"\{([a-z_]+)\}", lambda m: fields[m.group(1)], text)


def rel_href(target: str, page: str) -> str:
    """target: a path from the site's root ("" = the root, "dir/" = a folder, "#frag" kept); page: the page's path"""
    if re.match(r"[a-z]+:|/", target):
        return target
    path, _, frag = target.partition("#")
    here = posixpath.dirname(page) or "."
    if path == "" or path.endswith("/"):
        r = posixpath.relpath(path or ".", here)
        r = "./" if r == "." else r + "/"
    else:
        r = posixpath.relpath(path, here)
    return r + (f"#{frag}" if frag else "")


def is_current(entry: dict, page: str) -> bool:
    href = entry["href"]
    if "match" in entry:
        pats = entry["match"]
    elif re.match(r"[a-z]+:|/", href) or "#" in href:
        pats = []
    else:
        pats = [href + "index.html" if href == "" or href.endswith("/") else href]
    return any(fnmatch.fnmatchcase(page, p) for p in pats)


def header_html(man: dict, page: str, attrs: dict, slots: dict) -> str:
    site, nav, t = man["site"], man.get("nav", []), template()
    links = "".join(fill(t["link"], href=rel_href(e["href"], page), label=e["label"],
                         current=' aria-current="page"' if is_current(e, page) else "") for e in nav)
    name = site.get("name", site["prefix"])
    return fill(t["header"], title=attrs.get("title", name), title_after=slots.get("title-after", ""),
                nav_class="site" if nav else "site on-bar", nav_label=f"{name} pages" if nav else "Links",
                links=links, nav_after=slots.get("nav-after", ""), repo=site_repo_url(site),
                github_label="GitHub" if nav else f"{name} on GitHub")


def fill_page(text: str, page: str, man: dict) -> str:
    """the page with its marks filled; a doubled or unknown mark stops the build"""
    opens = list(HEADER_RE.finditer(text))
    if len(opens) > 1:
        raise SiteError(f"{page}: <!--w0ts:header--> more than once")
    if opens:
        m = opens[0]
        attrs = dict(re.findall(r'([a-z-]+)="([^"]*)"', m.group(1)))
        end, slots = m.end(), {}
        if text.count(HEADER_END) == 1 and text.index(HEADER_END) > m.end():
            body = text[m.end():text.index(HEADER_END)]
            bits = SLOT_RE.split(body)
            if bits[0].strip():
                raise SiteError(f"{page}: text between <!--w0ts:header--> and its first slot")
            slots = dict(zip(bits[1::2], bits[2::2]))
            end = text.index(HEADER_END) + len(HEADER_END)
        elif HEADER_END in text:
            raise SiteError(f"{page}: {HEADER_END} out of place")
        text = text[:m.start()] + header_html(man, page, attrs, slots) + text[end:]
    switcher = template()["switcher"]
    if text.count(SWITCHER_MARK) > 1:
        raise SiteError(f"{page}: {SWITCHER_MARK} more than once")
    if SWITCHER_MARK in text:
        text = text.replace(SWITCHER_MARK, switcher)
    elif opens and SWITCHER_URL not in text:
        text = with_switcher(text, page)
    left = re.search(r"<!--/?w0ts:[^>]*-->", text)
    if left:
        raise SiteError(f"{page}: a mark left unfilled: {left.group(0)}")
    return text


def with_switcher(text: str, page: str) -> str:
    if SWITCHER_URL in text:
        return text
    if text.count("</head>") != 1:
        raise SiteError(f"{page}: needs exactly one </head> for the switcher")
    return text.replace("</head>", template()["switcher"] + "</head>")


# ---- build --------------------------------------------------------------------------------------------------------

class Build:
    def __init__(self, preview: bool, with_: set, without: set):
        self.preview, self.with_, self.without = preview, with_, without

    def skip_reason(self, act: dict, repo: Path) -> str | None:
        needs = set(act.get("needs", []))
        if needs & self.without:
            return f"--without {','.join(sorted(needs & self.without))}"
        if "node" in needs and not shutil.which("node"):
            if self.preview:
                return "no node on the PATH"
            raise SiteError(f"{act['run'][:60]}: needs node, which is not on the PATH")
        for rel in act.get("requires", []):
            if not inside(repo, rel, "requires").exists():
                if self.preview:
                    return f"{rel} is missing"
                raise SiteError(f"{repo.name}: {rel} is missing (needed by: {act['run'][:60]})")
        if self.preview:
            mode, blocked = act.get("preview"), (needs & PREVIEW_SKIPS) - self.with_
            if mode == "skip":
                return "preview"
            if blocked and mode is None:
                return f"preview: needs {','.join(sorted(blocked))}"
        return None

    def run(self, act: dict, repo: Path, out: Path, site_out: Path, work: Path) -> None:
        cmd = act["run"]
        why = self.skip_reason(act, repo)
        if why:
            say(f"skipped ({why}): {cmd}")
            return
        if self.preview and (set(act.get("needs", [])) & PREVIEW_SKIPS) - self.with_ and act.get("preview") != "run":
            cmd = act["preview"]
        out.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, OUT=str(out), SITE_OUT=str(site_out), WORK=str(work), REPO=str(repo),
                   PREVIEW="1" if self.preview else "0", W0TS_SITE=str(Path(__file__).resolve()),
                   PYTHONDONTWRITEBYTECODE="1")   # (no .pyc left in the repo by its own build steps)
        say(f"run ({repo.name}): {cmd}")
        r = subprocess.run(["bash", "-c", cmd], cwd=repo, env=env, check=False)
        if r.returncode != 0:
            raise SiteError(f"{repo.name}: step failed ({r.returncode}): {cmd}")

    def copy(self, act: dict, repo: Path, out: Path, where: str) -> None:
        srcs = act["copy"] if isinstance(act["copy"], list) else [act["copy"]]
        dest = out / act.get("to", "")
        if "as" in act and (len(srcs) != 1 or srcs[0].endswith("/")):
            raise SiteError(f"{where}: \"as\" takes one file")
        for src in srcs:
            folder = src.endswith("/")
            base = inside(repo, src.rstrip("/"), where)
            found = sorted(repo.glob(src.rstrip("/"))) if any(c in src for c in "*?[") else [base] if base.exists() else []
            if not found:
                if act.get("optional") == "preview" and self.preview:
                    say(f"preview: {src} is missing, left out")
                    continue
                raise SiteError(f"{where}: {src} is missing")
            for f in found:
                if folder:
                    shutil.copytree(f, dest, copy_function=shutil.copyfile, dirs_exist_ok=True)
                    continue
                if f.is_dir():
                    raise SiteError(f"{where}: {src} is a folder: write it {src}/")
                target = dest / act.get("as", f.name)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, target)
                if act.get("switcher") and target.suffix == ".html":
                    target.write_text(with_switcher(target.read_text(encoding="utf-8"), str(target)), encoding="utf-8")

    def actions(self, acts: list, repo: Path, out: Path, site_out: Path, work: Path, man: dict) -> None:
        for i, act in enumerate(acts):
            where = f"{repo.name} action {i + 1}"
            kind = action_kind(act, where)
            if kind == "copy":
                out.mkdir(parents=True, exist_ok=True)
                self.copy(act, repo, out, where)
            elif kind == "run":
                self.run(act, repo, out, site_out, work)
            else:
                used = (repo / act["use"]).resolve() if act["use"] != "." else repo
                if not (used / "site.json").is_file():
                    raise SiteError(f"{where}: {act['use']} has no site.json (an empty submodule? "
                                    f"git submodule update --init --recursive {act['use']})")
                uman = man if used == repo else load_manifest(used)
                group = uman.get("groups", {}).get(act["group"])
                if group is None:
                    raise SiteError(f"{where}: {act['use']}/site.json has no group {act['group']!r}")
                say(f"use {act['use']} group {act['group']} into {act.get('to') or '.'}")
                self.actions(group, used, out / act.get("to", ""), site_out, work, uman)


def finish(out: Path, man: dict) -> int:
    filled = 0
    for page in sorted(out.rglob("*.html")):
        text = page.read_text(encoding="utf-8", errors="surrogateescape")
        if "<!--w0ts:" not in text and "<!--/w0ts:" not in text:
            continue
        page.write_text(fill_page(text, page.relative_to(out).as_posix(), man), encoding="utf-8", errors="surrogateescape")
        filled += 1
    index = man["site"].get("index")
    if index:
        if (out / "index.html").exists():
            raise SiteError(f"\"index\": {index}, but index.html is already laid out")
        shutil.copyfile(inside(out, index, "index"), out / "index.html")
    if man["site"].get("nojekyll", True):
        (out / ".nojekyll").write_text("")
    return filled


def repo_state(repo: Path, skip: list) -> set:
    r = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "--ignored", "--untracked-files=all"],
                       capture_output=True, text=True, check=False)
    rel = [os.path.relpath(p, repo) for p in skip]
    return {ln for ln in r.stdout.splitlines() if not any(ln[3:].startswith(s) for s in rel)} if r.returncode == 0 else set()


def build(repo: Path, out: Path, preview=False, with_=(), without=(), replace=False) -> None:
    repo, out = repo.resolve(), out.resolve()
    man = load_manifest(repo)
    if out == repo or out in repo.parents:
        raise SiteError(f"{out}: OUT may not hold the repository")
    if out.exists() and any(out.iterdir()) and not replace:
        raise SiteError(f"{out}: not empty (--replace empties it)")
    b = Build(preview, set(with_), set(without))
    out.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=".w0ts-work-", dir=out.parent))
    before = repo_state(repo, [out, work])
    try:
        stage, scratch = work / "out", work / "tmp"
        stage.mkdir()
        scratch.mkdir()
        for act in man.get("checks", []):
            say(f"check: {act.get('why', act.get('run', ''))}")
            try:
                b.run(act, repo, stage, stage, scratch)
            except SiteError as e:
                if not preview:
                    raise
                say(f"WARNING: a check failed, the preview goes on: {e}")
        b.actions(man.get("build", []), repo, stage, stage, scratch, man)
        filled = finish(stage, man)
        if out.exists():
            shutil.rmtree(out)
        stage.rename(out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    after = repo_state(repo, [out, work])
    if after != before:
        say(f"WARNING: the repository changed during the build: {sorted(after ^ before)[:8]}")
    n = sum(1 for p in out.rglob("*") if p.is_file())
    say(f"{man['site'].get('name', '')} laid out in {out}: {n} files, {filled} page(s) with the w0ts header"
        + (" (preview)" if preview else ""))


# ---- check --------------------------------------------------------------------------------------------------------

def check(repo: Path) -> list:
    """static checks: the manifest, every source, the marks in the source pages; -> the problems"""
    problems, repo = [], repo.resolve()
    try:
        man = load_manifest(repo)
    except SiteError as e:
        return [str(e)]

    def acts(lst: list, r: Path, m: dict, where: str) -> None:
        for i, act in enumerate(lst):
            if "copy" in act:
                for src in act["copy"] if isinstance(act["copy"], list) else [act["copy"]]:
                    found = sorted(r.glob(src.rstrip("/"))) if any(c in src for c in "*?[") else [r / src.rstrip("/")]
                    found = [f for f in found if f.exists()]
                    if not found and act.get("optional") != "preview":
                        problems.append(f"{where} {i + 1}: {src} is missing")
                    for f in found:
                        for page in ([f] if f.suffix == ".html" else sorted(f.rglob("*.html")) if f.is_dir() else []):
                            problems.extend(page_marks(page))
            elif "use" in act:
                used = r if act["use"] == "." else (r / act["use"]).resolve()
                if not (used / "site.json").is_file():
                    problems.append(f"{where} {i + 1}: {act['use']} has no site.json (an empty submodule?)")
                    continue
                um = m if used == r else load_manifest(used)
                if act["group"] not in um.get("groups", {}):
                    problems.append(f"{where} {i + 1}: {act['use']} has no group {act['group']}")
                else:
                    acts(um["groups"][act["group"]], used, um, f"{act['use']} group {act['group']}")
    acts(man.get("build", []), repo, man, "action")
    for name, lst in man.get("groups", {}).items():
        acts(lst, repo, man, f"group {name}")
    return problems


def page_marks(page: Path) -> list:
    text = page.read_text(encoding="utf-8", errors="replace")
    probs = []
    n = len(HEADER_RE.findall(text))
    if n > 1 or text.count(SWITCHER_MARK) > 1:
        probs.append(f"{page}: a w0ts mark more than once")
    if n and '<header class="site"' in text:
        probs.append(f"{page}: both <!--w0ts:header--> and a hand-written <header class=\"site\">")
    if not n and '<header class="site"' in text:
        say(f"note: {page.name} keeps a hand-written header (no <!--w0ts:header-->)")
    return probs


# ---- serve --------------------------------------------------------------------------------------------------------

def find_sites(root: Path, overrides: dict) -> dict:
    """{prefix: repo path} for every local site"""
    sites = {}
    for path in [HUB] + sorted(p for p in root.iterdir() if p.is_dir() and p != HUB):
        try:
            prefix = load_manifest(path)["site"]["prefix"] if (path / "site.json").is_file() else None
        except SiteError as e:
            say(f"{path.name}: {e}")
            continue
        if prefix is not None and prefix not in sites:
            sites[prefix] = path
    conf = {}
    if CONFIG.is_file():
        conf = json.loads(CONFIG.read_text(encoding="utf-8"))
    for prefix, path in {**conf, **overrides}.items():
        sites[prefix] = Path(os.path.expanduser(path)).resolve()
    return sites


def cache_dir(cache: Path, prefix: str) -> Path:
    return cache / (prefix or "_hub")


def live_files(repo: Path, man: dict) -> dict:
    """a "live" site (the hub): {url path: file}, its copy sources straight from the repository"""
    files = {}
    for act in man.get("build", []):
        if "copy" not in act:
            continue
        to = Path(act.get("to", ""))
        for src in act["copy"] if isinstance(act["copy"], list) else [act["copy"]]:
            f = repo / src.rstrip("/")
            if f.is_file():
                files[(to / act.get("as", f.name)).as_posix()] = f
            elif f.is_dir():
                files.update({(to / g.relative_to(f)).as_posix(): g for g in sorted(f.rglob("*")) if g.is_file()})
    return files


class Served:
    def __init__(self, sites: dict, roots: dict, live: dict, failed: dict | None = None):
        self.sites, self.roots, self.live = sites, roots, live   # prefix -> repo, prefix -> served dir, prefix -> files
        self.failed = failed or {}                               # prefix -> why its build failed (its links stay local)
        self.prefixes = set(roots) | set(live) | set(self.failed)


def rewrite(text: str, served: set, hub_files: set) -> str:
    def sub(m: re.Match) -> str:
        seg = m.group(1)
        if seg and seg in served:
            return "/" + seg
        if "" in served and (seg == "" or seg in hub_files):
            return "/" + seg
        return m.group(0)
    return re.sub(r"https://w0ts\.github\.io/([^\s\"'<>()#?/\\]*)", sub, text)


TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
         ".css": "text/css; charset=utf-8", ".json": "application/json", ".webmanifest": "application/manifest+json",
         ".wasm": "application/wasm", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
         ".webp": "image/webp", ".ico": "image/x-icon", ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8",
         ".zip": "application/zip", ".syx": "application/octet-stream", ".fwsc": "application/octet-stream",
         ".ttf": "font/ttf", ".woff2": "font/woff2", ".bin": "application/octet-stream"}
REWRITE = {".html", ".js", ".mjs", ".css", ".json", ".webmanifest"}


def make_handler(srv: Served):
    hub_files = set(srv.live.get("", {}))

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            if args and str(args[1])[:1] in "45":
                say(f"{self.command} {self.path} -> {args[1]}")

        def locate(self, path: str):
            parts = path.lstrip("/").split("/", 1)
            if parts[0] in srv.prefixes and parts[0]:
                prefix, rest = parts[0], parts[1] if len(parts) > 1 else None
            else:
                prefix, rest = "", path.lstrip("/")
            if prefix not in srv.prefixes:
                return None, None
            if prefix in srv.failed:
                return "failed", prefix
            if rest is None:
                return "redirect", f"/{prefix}/"
            if prefix in srv.live:
                return srv.live[prefix].get(rest or "index.html") or srv.live[prefix].get(rest.rstrip("/") + "/index.html"), None
            root = srv.roots[prefix]
            f = (root / rest).resolve()
            if f != root and root not in f.parents:
                return None, None
            if f.is_dir():
                if rest and not rest.endswith("/"):
                    return "redirect", path + "/"
                f = f / "index.html"
            return (f if f.is_file() else None), None

        def do_GET(self):
            self.send(head=False)

        def do_HEAD(self):
            self.send(head=True)

        def send(self, head: bool):
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            f, redirect = self.locate(path)   # (for "failed": the prefix)
            if f == "redirect":
                self.send_response(301)
                self.send_header("Location", redirect)
                self.end_headers()
                return
            if f == "failed":
                self.send_error(503, f"{redirect}: the local build failed", srv.failed[redirect])
                return
            if f is None:
                self.send_error(404, "not on any local site")
                return
            data = f.read_bytes()
            if f.suffix in REWRITE:
                try:
                    data = rewrite(data.decode("utf-8"), srv.prefixes, hub_files).encode("utf-8")
                except UnicodeDecodeError:
                    pass
            self.send_response(200)
            self.send_header("Content-Type", TYPES.get(f.suffix.lower(), "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            if not head:
                self.wfile.write(data)
    return Handler


def port_free(port: int) -> str | None:
    if port in RESERVED_PORTS:
        return f"port {port} is reserved ({RESERVED_PORTS[port]})"
    for fam, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(fam, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                if s.connect_ex((host, port)) == 0:
                    return f"port {port} already answers on {host}"
        except OSError:
            pass
    return None


def build_one(prefix: str, repo: Path, cache: Path) -> tuple:
    """one site's preview build in its own process, its output in <cache>/<prefix>.log: (ok, seconds, log)"""
    out, log = cache_dir(cache, prefix), cache / f"{prefix or '_hub'}.log"
    cache.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    with open(log, "w", encoding="utf-8") as f:
        rc = subprocess.call([sys.executable, str(Path(__file__).resolve()), "build", str(repo), str(out),
                              "--preview", "--replace"], stdout=f, stderr=subprocess.STDOUT)
    return rc == 0, time.monotonic() - t0, log


def last_line(log: Path) -> str:
    try:
        lines = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
    except OSError:
        return ""
    return lines[-1][:120] if lines else ""


def finished_with_progress(jobs: dict, cache: Path, t0: float):
    """the jobs as they finish; every PROGRESS_SECONDS, one line per site still building with its log's last line"""
    pending = set(jobs)
    while pending:
        done, pending = concurrent.futures.wait(pending, timeout=PROGRESS_SECONDS,
                                                return_when=concurrent.futures.FIRST_COMPLETED)
        yield from done
        if not done:
            for job in sorted(pending, key=lambda j: jobs[j]):
                p = jobs[job]
                log = cache / f"{p or '_hub'}.log"
                say(f"  still building {p} ({time.monotonic() - t0:.0f} s): {last_line(log)}")


def build_all(sites: dict, cache: Path) -> tuple:
    """every site built afresh, side by side (BUILD_WORKERS at once): ({prefix: served folder}, {prefix: why it failed})"""
    roots, failed = {}, {}
    say(f"building {len(sites)} sites from the local checkouts...")
    t0 = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=BUILD_WORKERS) as pool:
        jobs = {pool.submit(build_one, p, r, cache): p for p, r in sites.items()}
        for job in finished_with_progress(jobs, cache, t0):
            prefix = jobs[job]
            ok, secs, log = job.result()
            if ok:
                roots[prefix] = cache_dir(cache, prefix)
                say(f"built {prefix} ({secs:.1f} s)")
                continue
            last = [ln for ln in log.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()][-1:]
            failed[prefix] = f"{last[0] if last else 'no output'} (all of it: {log})"
            say(f"{prefix}: NOT built: {failed[prefix]}")
    return roots, failed


def serve(args) -> int:
    overrides = dict(r.split("=", 1) for r in args.repo)
    sites = find_sites(args.root, overrides)
    only = set(filter(None, (args.only or "").split(","))) or None
    if only:
        unknown_ = only - set(sites)
        if unknown_:
            say(f"--only: no local site {', '.join(sorted(unknown_))} (local: {', '.join(sorted(sites))})")
            return 2
        sites = {p: r for p, r in sites.items() if p in only}
    if args.list:
        return list_sites(sites, args.cache)
    why = port_free(args.port)
    if why:
        say(f"{why}: pick another with --port")
        return 2
    live = {}
    for prefix, repo in sites.items():
        man = load_manifest(repo)
        if man.get("live"):
            live[prefix] = live_files(repo, man)
    roots, failed = build_all({p: r for p, r in sites.items() if p not in live}, args.cache)
    if SITE_STYLE.is_dir() and "site-style" not in sites:
        roots["site-style"] = SITE_STYLE
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(Served(sites, roots, live, failed)))
    for prefix in sorted(set(roots) | set(live)):
        print(f"  http://127.0.0.1:{args.port}/{prefix + '/' if prefix else ''}", flush=True)
    say(f"serving on http://127.0.0.1:{args.port}/ (Ctrl-C stops)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


def list_sites(sites: dict, cache: Path) -> int:
    local = {f"https://w0ts.github.io/{p}/".replace("io//", "io/") for p in sites}
    for prefix, repo in sorted(sites.items()):
        state = "live" if load_manifest(repo).get("live") else "local"
        print(f"{'/' + prefix + '/' if prefix else '/':28} {state:10} {repo}")
    for p in projects():
        if p["url"] not in local:
            print(f"{urllib.parse.urlsplit(p['url']).path:28} {'not local':10} (no site.json under {HUB.parent})")
    if SITE_STYLE.is_dir():
        print(f"{'/site-style/':28} {'live':10} {SITE_STYLE}")
    return 0


# ---- the command line ---------------------------------------------------------------------------------------------

def split(v: str) -> set:
    return set(filter(None, v.split(",")))


def main(argv: list) -> int:
    p = argparse.ArgumentParser(prog="w0ts_site.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="lay a site out in OUT")
    b.add_argument("repo", type=Path)
    b.add_argument("out", type=Path)
    b.add_argument("--preview", action="store_true")
    b.add_argument("--with", dest="with_", default="", help="tags a preview runs anyway: network,gh,toolchain,emcc,long")
    b.add_argument("--without", default="", help="tags skipped in any build (e.g. node: no DNX)")
    b.add_argument("--replace", action="store_true", help="empty a non-empty OUT")
    c = sub.add_parser("check", help="check site.json, its sources and the marks")
    c.add_argument("repos", nargs="*", type=Path)
    c.add_argument("--root", type=Path, default=HUB.parent)
    c.add_argument("--repo", action="append", default=[], metavar="PREFIX=PATH")
    s = sub.add_parser("serve", help="serve every local site under its Pages prefix")
    s.add_argument("--only", default="")
    s.add_argument("--port", type=int, default=8090)
    s.add_argument("--list", action="store_true")
    s.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    s.add_argument("--repo", action="append", default=[], metavar="PREFIX=PATH", help="a site's repository (a worktree)")
    s.add_argument("--root", type=Path, default=HUB.parent, help="where the repositories are (default: beside the hub)")
    a = p.parse_args(argv)
    try:
        if a.cmd == "build":
            bad = (split(a.with_) | split(a.without)) - TAGS
            if bad:
                raise SiteError(f"unknown tag(s) {', '.join(sorted(bad))}")
            build(a.repo, a.out, a.preview, split(a.with_), split(a.without), a.replace)
            return 0
        if a.cmd == "check":
            repos = a.repos or list(find_sites(a.root, dict(r.split("=", 1) for r in a.repo)).values())
            bad = 0
            for repo in repos:
                problems = check(repo)
                say(f"{repo}: " + ("ok" if not problems else f"{len(problems)} problem(s)"))
                for pr in problems:
                    print(f"  {pr}")
                bad += bool(problems)
            return 1 if bad else 0
        return serve(a)
    except SiteError as e:
        say(f"error: {e}")
        return 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        say("stopped (Ctrl-C)")
        sys.exit(130)
