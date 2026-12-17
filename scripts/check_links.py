#!/usr/bin/env python3
"""Check an accelerator's links into sibling liferay-se repositories.

For every symlink tracked in the accelerator (any depth) that points into a
sibling repository, check through the GitHub API that the sibling:

  1. calls the shared release workflow (.github/workflows/release.yml),
  2. has a release, and
  3. contains the linked path at that release's tag.

Writes a Markdown report (to $GITHUB_STEP_SUMMARY when set) and exits 1 when a
problem is found and --fail is given.

  GH_TOKEN=... python3 check_links.py --owner liferay-se [--fail]

Needs a token that can read the sibling repositories (the workflow's own
GITHUB_TOKEN can only read the accelerator).
"""

import argparse
import json
import os
import posixpath
import subprocess
import sys
import urllib.error
import urllib.request


def tracked_symlinks():
    """(path, target) for every symlink git tracks: mode 120000."""
    out = subprocess.run(
        ["git", "ls-files", "-s"], capture_output=True, text=True, check=True).stdout
    links = []
    for line in out.splitlines():
        meta, path = line.split("\t", 1)
        mode, blob = meta.split()[:2]
        if mode != "120000":
            continue
        target = subprocess.run(
            ["git", "cat-file", "-p", blob], capture_output=True, text=True,
            check=True).stdout
        links.append((path, target.strip()))
    return links


def resolve(path, target):
    """Map a relative link target to (sibling repository, path inside it)."""
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
    if not joined.startswith("../"):
        return None, None  # inside the accelerator
    rest = joined[3:]
    if "/" not in rest:
        return rest, ""
    repository, inside = rest.split("/", 1)
    return repository, inside


def api(token, url):
    request = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read() or b"null")
    except urllib.error.HTTPError as error:
        return error.code, None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--owner", default="liferay-se")
    parser.add_argument("--fail", action="store_true",
                        help="exit 1 when a problem is found")
    parser.add_argument("--ignore", action="append", default=["liferay-workspace-ai"],
                        help="sibling repositories that provide no deployable components")
    args = parser.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("GH_TOKEN is required")

    api_base = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    rows, problems = [], 0
    cache = {}

    for path, target in tracked_symlinks():
        repository, inside = resolve(path, target)
        if repository is None or repository in args.ignore:
            continue

        if repository not in cache:
            base = f"{api_base}/repos/{args.owner}/{repository}"
            status, _ = api(token, base)
            if status != 200:
                cache[repository] = {"error": f"repository not readable (HTTP {status})"}
            else:
                wf_status, _ = api(token, base + "/contents/.github/workflows/release.yml")
                rel_status, release = api(token, base + "/releases/latest")
                cache[repository] = {
                    "base": base,
                    "workflow": wf_status == 200,
                    "tag": release.get("tag_name") if rel_status == 200 and release else None,
                }
        info = cache[repository]

        if "error" in info:
            result = info["error"]
        elif not info["workflow"]:
            result = "no release workflow: add .github/workflows/release.yml"
        elif not info["tag"]:
            result = "no release yet: tag v* to publish one"
        else:
            status, _ = api(token, f'{info["base"]}/contents/{inside}?ref={info["tag"]}')
            result = "ok" if status == 200 else f'{inside} is not in {info["tag"]}: tag a new release'

        if result != "ok":
            problems += 1
        rows.append((path, f"{repository}/{inside}", info.get("tag") or "", result))

    report = ["## Links into liferay-se repositories", "",
              "| Link | Target | Release | Result |", "| --- | --- | --- | --- |"]
    report += [f"| `{a}` | `{b}` | {c} | {d} |" for a, b, c, d in rows]
    report += ["", f"{len(rows)} link(s), {problems} problem(s)."]
    text = "\n".join(report) + "\n"

    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text)

    if problems and args.fail:
        sys.exit(1)


if __name__ == "__main__":
    main()
