"""
mitmproxy addon that simulates a restricted network for testing this branch.

Policy (deny by default):
  * raw.githubusercontent.com, api.github.com  -> allowed, text only
  * github.com                                 -> browsing only (no git clone, non-HTML blocked)
  * registry.npmjs.org                         -> allowed; versions < MIN_AGE_DAYS hidden
  * pypi.org, files.pythonhosted.org           -> allowed; files < MIN_AGE_DAYS hidden
  * anything else                              -> 403
On text hosts, requests for blocked extensions and responses that look binary
are refused, regardless of file name.

Env:
  MIN_AGE_DAYS         package age floor for npm/PyPI (default 14)
  EXTRA_ALLOWED_HOSTS  comma-separated extra hosts treated like text hosts
"""

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

from mitmproxy import http

MIN_AGE = timedelta(days=float(os.environ.get("MIN_AGE_DAYS", "14")))

TEXT_HOSTS = {"raw.githubusercontent.com", "api.github.com"} | {
    h.strip().lower()
    for h in os.environ.get("EXTRA_ALLOWED_HOSTS", "").split(",")
    if h.strip()
}
BROWSE_HOSTS = {"github.com"}
NPM_HOSTS = {"registry.npmjs.org"}
PYPI_HOSTS = {"pypi.org", "files.pythonhosted.org"}

BLOCKED_EXTS = {
    # scripts / sources
    "py", "pyw", "sh", "bash", "zsh", "fish", "pl", "pm", "rb", "php", "phtml",
    "js", "mjs", "cjs", "bat", "cmd", "com", "ps1", "psm1", "vbs", "go", "rs",
    "c", "h", "cpp", "cxx", "cc", "hpp", "java", "kt", "ts", "tsx", "jsx",
    "tcl", "jar",
    # binaries / archives
    "exe", "dll", "so", "dylib", "msi", "bin", "zip", "gz", "tgz", "tar",
    "xz", "bz2", "7z", "rar", "zst", "whl", "deb", "rpm", "appimage",
}
BINARY_MAGIC = (
    b"MZ", b"PK\x03\x04", b"\x1f\x8b", b"\x7fELF", b"7z\xbc\xaf\x27\x1c",
    b"Rar!", b"\xfd7zXZ", b"(\xb5/\xfd", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe",
    b"%PDF",
)
GIT_PATH = re.compile(r"/info/refs$|/git-upload-pack$|/git-receive-pack$|\.git/?$")
NPM_PACKUMENT = re.compile(r"^/(@[^/]+(/|%2[fF]))?[^/@-][^/]*$")

log = logging.getLogger("sim-policy")


def _now():
    return datetime.now(timezone.utc)


def _parse_time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def _vkey(v):
    core = v.split("+")[0].split("-")[0]
    try:
        return tuple(int(x) for x in core.split("."))
    except ValueError:
        return (0,)


def _ext(path):
    base = path.rsplit("/", 1)[-1]
    i = base.rfind(".")
    return base[i + 1:].lower() if i > 0 else ""


def _is_binary(body):
    return b"\x00" in body[:8192] or body.startswith(BINARY_MAGIC)


def _note(flow, verdict, reason):
    url = flow.request.pretty_url
    log.info("%-5s %-28s %s %s", verdict, reason, flow.request.method,
             url if len(url) <= 160 else url[:157] + "...")


def _block(flow, reason, response_phase=False):
    flow.metadata["sim_blocked"] = True
    flow.response = http.Response.make(
        403, f"sim-policy: blocked ({reason})\n", {"Content-Type": "text/plain"})
    _note(flow, "BLOCK", reason + (" [resp]" if response_phase else ""))


class Policy:
    def request(self, flow: http.HTTPFlow):
        host = flow.request.pretty_host.lower()
        path = flow.request.path.split("?", 1)[0]

        if host in NPM_HOSTS:
            if NPM_PACKUMENT.match(path):
                # full packument carries per-version publish times
                flow.request.headers["accept"] = "application/json"
            return
        if host in PYPI_HOSTS:
            if path.startswith("/simple/"):
                flow.request.headers["accept"] = "application/vnd.pypi.simple.v1+json"
            return

        if host in BROWSE_HOSTS:
            ua = flow.request.headers.get("user-agent", "")
            if GIT_PATH.search(path) or ua.startswith("git/"):
                return _block(flow, "git clone")
        elif host not in TEXT_HOSTS:
            return _block(flow, "host not allowed")

        ext = _ext(path)
        if ext in BLOCKED_EXTS:
            return _block(flow, f"extension .{ext}")

    def response(self, flow: http.HTTPFlow):
        if flow.metadata.get("sim_blocked") or flow.response is None:
            return
        host = flow.request.pretty_host.lower()
        path = flow.request.path.split("?", 1)[0]
        resp = flow.response

        if host in NPM_HOSTS:
            if resp.status_code == 200 and NPM_PACKUMENT.match(path):
                self._filter_npm(flow)
            return _note(flow, "ALLOW", "npm")
        if host in PYPI_HOSTS:
            if resp.status_code == 200 and path.startswith("/simple/"):
                self._filter_pypi(flow)
            return _note(flow, "ALLOW", "pypi")

        body = resp.content or b""
        if _is_binary(body):
            return _block(flow, "binary content", response_phase=True)
        if host in BROWSE_HOSTS and not (300 <= resp.status_code < 400):
            ctype = resp.headers.get("content-type", "")
            if "text/html" not in ctype:
                return _block(flow, f"github.com non-HTML ({ctype or '?'})",
                              response_phase=True)
        _note(flow, "ALLOW", "text")

    # ---- package-age filtering -------------------------------------------

    def _filter_npm(self, flow):
        try:
            doc = json.loads(flow.response.content)
        except ValueError:
            return
        times = doc.get("time") or {}
        cutoff = _now() - MIN_AGE
        versions = doc.get("versions") or {}
        keep = {v for v in versions if v in times and _parse_time(times[v]) <= cutoff}
        hidden = len(versions) - len(keep)
        if not hidden:
            return
        doc["versions"] = {v: versions[v] for v in keep}
        doc["time"] = {k: t for k, t in times.items()
                       if k in keep or k in ("created", "modified")}
        tags = doc.get("dist-tags") or {}
        for tag, v in list(tags.items()):
            if v in keep:
                continue
            stable = sorted((x for x in keep if "-" not in x), key=_vkey)
            if tag == "latest" and stable:
                tags[tag] = stable[-1]
            else:
                del tags[tag]
        flow.response.text = json.dumps(doc)
        log.info("AGE   npm %s: hid %d version(s) < %s old, latest=%s",
                 doc.get("name"), hidden, MIN_AGE, tags.get("latest"))

    def _filter_pypi(self, flow):
        try:
            doc = json.loads(flow.response.content)
        except ValueError:
            return
        cutoff = _now() - MIN_AGE
        files = doc.get("files") or []
        kept = [f for f in files
                if f.get("upload-time") and _parse_time(f["upload-time"]) <= cutoff]
        if len(kept) == len(files):
            return
        doc["files"] = kept
        flow.response.text = json.dumps(doc)
        log.info("AGE   pypi %s: hid %d file(s) < %s old",
                 doc.get("name"), len(files) - len(kept), MIN_AGE)


addons = [Policy()]
