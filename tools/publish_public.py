#!/usr/bin/env python3
"""Build the public site tree for woochangkang/us_legislature from this (private) research repository.

    python3 tools/publish_public.py <public-clone-dir>

What goes public: password-encrypted HTML pages, CSS/JS, page images, the PDF viewer library, and copies of
government source documents (PDF, Congressional Record .htm, House Clerk vote XML). What stays private: analysis
data (CSV/JSON), notes, raw API responses, scripts, workflows, and this repository's history.

Pages that read JSON at runtime (IRA viewer and procedure tables, NDAA votes tab) get that JSON embedded in the
page before encryption, and a small fetch() shim serves it, so no data file has to be published.

Source of truth for page content is the committed encrypted pages (decrypted with .pagelock.json), not .plain/.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import pages_lock as pl  # noqa: E402

# files copied as-is (besides the HTML pages, which are decrypted, patched, and re-encrypted)
KEEP_EXT = {".css", ".js", ".pdf", ".webp", ".png", ".svg", ".jpg", ".jpeg", ".ico", ".woff", ".woff2", ".ttf",
            ".pfb", ".bcmap", ".wasm", ".htm"}
KEEP_EXTRA = {"aukus/votes": {".xml"}, "ira/procedure": {".xml"}}  # House Clerk roll-call / BILLSTATUS XML (government records)
SKIP_DIRS = {".git", ".github", ".plain", "tools", "coupang/data", "coupang/documents"}
# runtime JSON to embed: page -> {key the page fetches: file in this repo}
EMBED = {
    "ira/viewer.html": {"research-data.json": "ira/research-data.json", "highlights.json": "ira/highlights.json"},
    "ira/index.html": {f"procedure/{n}.json": f"ira/procedure/{n}.json" for n in ("amendments", "sponsors", "votes", "committee")},
    "ndaa_korea/index.html": {"data/member_votes.json": "ndaa_korea/data/member_votes.json"},
}
SHIM = ("<script>(function(){var E=JSON.parse(document.getElementById('embedded-data').textContent);var f=window.fetch.bind(window);"
        "window.fetch=function(u,o){var k=String(u&&u.url||u).split('?')[0].split('#')[0].replace(/^\\.\\//,'');"
        "if(Object.prototype.hasOwnProperty.call(E,k)){return Promise.resolve(new Response(JSON.stringify(E[k]),"
        "{status:200,headers:{'Content-Type':'application/json'}}));}return f(u,o);};})();</script>")


def skipped(rel):
    s = rel.as_posix()
    return any(s == d or s.startswith(d + "/") for d in SKIP_DIRS)


def keep_asset(rel):
    if skipped(rel) or rel.suffix == ".html":
        return False
    if "vendor" in rel.parts:  # pdf.js and its fonts/cmaps (includes JSON it needs)
        return True
    extra = next((exts for d, exts in KEEP_EXTRA.items() if rel.as_posix().startswith(d + "/")), set())
    return rel.suffix.lower() in KEEP_EXT | extra


def decrypt_all(out):
    pw = json.loads((ROOT / ".pagelock.json").read_text(encoding="utf-8"))
    for key, p in pl.pages():
        rel = p.relative_to(ROOT)
        dst = out / rel.parent
        dst.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, STATICRYPT_PASSWORD=pw.get(key, pw["root"]))
        subprocess.run(["npx", "--yes", "staticrypt@3", str(p), "--decrypt", "-d", str(dst), "--config", ".staticrypt.json"],
                       env=env, cwd=ROOT, check=True, capture_output=True)
        if pl.MARK in (dst / p.name).read_text(encoding="utf-8", errors="ignore")[:20000]:
            sys.exit(f"decrypt failed: {rel}")


def embed(page, mapping):
    data = {k: json.loads((ROOT / v).read_text(encoding="utf-8")) for k, v in mapping.items()}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    s = page.read_text(encoding="utf-8")
    m = re.search(r"<head[^>]*>", s, re.I)
    if not m:
        sys.exit(f"no <head> in {page}")
    tag = f'<script type="application/json" id="embedded-data">{blob}</script>{SHIM}'
    page.write_text(s[:m.end()] + tag + s[m.end():], encoding="utf-8")


def local_links(html):
    for m in re.finditer(r'(?:href|src|data-src)="([^"#?][^"]*)"', html):
        u = m.group(1)
        if not re.match(r"[a-z]+:|//|\$\{", u):
            yield u.split("#")[0].split("?")[0]


def main(public):
    public = Path(public).resolve()
    if not (public / ".git").exists():
        sys.exit(f"{public} is not a git clone")
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "site"
        stage.mkdir()
        decrypt_all(stage)
        for page, mapping in EMBED.items():
            embed(stage / page, mapping)
        n_assets = 0
        for p in ROOT.rglob("*"):
            rel = p.relative_to(ROOT)
            if p.is_file() and keep_asset(rel):
                (stage / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, stage / rel)
                n_assets += 1
        (stage / "coupang").mkdir(exist_ok=True)
        for p in (ROOT / "coupang").glob("*.html"):  # plaintext redirect stubs to the coupang-atlas repository
            shutil.copy2(p, stage / "coupang" / p.name)
        (stage / ".nojekyll").write_text("")
        # links to files kept private become plain text; anything else unresolved is reported
        missing, unlinked = set(), 0
        for page in stage.rglob("*.html"):
            text = page.read_text(encoding="utf-8", errors="ignore")

            def gone(u, page=page):
                u = u.split("#")[0].split("?")[0]
                if not u or re.match(r"[a-z]+:|//|\$\{", u):
                    return False
                t = (page.parent / u).resolve()
                t = t / "index.html" if t.is_dir() else t
                return stage.resolve() in t.parents and not t.exists() and (ROOT / t.relative_to(stage.resolve())).exists()

            def plain(m):
                nonlocal unlinked
                if gone(m.group(1)):
                    unlinked += 1
                    return f'<span class="unpublished" title="비공개 자료(연구 저장소에만 보관)">{m.group(2)}</span>'
                return m.group(0)
            new = re.sub(r'<a\b[^>]*?\bhref="([^"]+)"[^>]*>(.*?)</a>', plain, text, flags=re.S)
            if new != text:
                page.write_text(new, encoding="utf-8")
            for u in local_links(new):
                target = (page.parent / u).resolve()
                if target.is_dir():
                    target = target / "index.html"
                if not target.exists() and stage.resolve() in target.parents:
                    missing.add(target.relative_to(stage.resolve()).as_posix())
        # encrypt with the same passwords, salt, and per-section 'remember me' keys
        shutil.copy2(ROOT / ".pagelock.json", stage / ".pagelock.json")
        shutil.copy2(ROOT / ".staticrypt.json", stage / ".staticrypt.json")
        pl.ROOT, pl.PLAIN, pl.CONF = stage, Path(tmp) / "plain", stage / ".pagelock.json"
        pl.lock()
        for f in (".pagelock.json", ".staticrypt.json"):
            (stage / f).unlink()
        n_pages = len(pl.pages())
        plain = [p for _, p in pl.pages() if not pl.is_locked(p)]
        if plain:
            sys.exit(f"plaintext page left: {plain}")
        # replace the public tree (keep its .git and README)
        for p in public.iterdir():
            if p.name not in (".git", "README.md"):
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in stage.iterdir():
            (shutil.copytree if p.is_dir() else shutil.copy2)(p, public / p.name)
    print(f"public tree written to {public}: {n_pages} encrypted pages, {n_assets} assets, {unlinked} link(s) to private files made plain text")
    if missing:
        print(f"{len(missing)} other unresolved local link target(s):")
        for m in sorted(missing):
            print("  ", m)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else sys.exit(__doc__))
