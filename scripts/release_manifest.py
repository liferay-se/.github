#!/usr/bin/env python3
"""Write release.json for a liferay-se shared repository.

Lists what the repository provides, so the provisioner and the link check can
look components up by name instead of by file name:

  python3 release_manifest.py <tag> > release.json

Run from the repository root (a Liferay workspace).
"""

import json
import os
import re
import subprocess
import sys


def client_extension_types(yaml_path):
    """Types declared in a client-extension.yaml (minimal reader: no PyYAML)."""
    types = []
    for line in open(yaml_path, encoding="utf-8"):
        match = re.match(r"^\s+type:\s*(\S+)\s*$", line)
        if match:
            types.append(match.group(1))
    return sorted(set(types))


def kind_of(types):
    if "siteInitializer" in types:
        return "siteInitializer"
    if "batch" in types:
        return "batch"
    frontend = {"globalCSS", "globalJS", "jsImportMapsEntry", "themeCSS",
                "themeFavicon", "themeSpritemap", "customElement", "iframe",
                "fdsCellRenderer", "fdsFilter", "staticContent", "editorConfigContributor"}
    if frontend & set(types):
        return "frontend"
    return "other"


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: release_manifest.py <tag>")
    tag = sys.argv[1]

    product = None
    if os.path.exists("gradle.properties"):
        for line in open("gradle.properties", encoding="utf-8"):
            match = re.match(r"^\s*liferay\.workspace\.product\s*=\s*(\S+)", line)
            if match:
                product = match.group(1)

    components = []

    if os.path.isdir("client-extensions"):
        for name in sorted(os.listdir("client-extensions")):
            yaml_path = os.path.join("client-extensions", name, "client-extension.yaml")
            if not os.path.isfile(yaml_path):
                continue
            types = client_extension_types(yaml_path)
            is_microservice = os.path.isdir(
                os.path.join("client-extensions", name, "src", "main", "java"))
            components.append({
                "name": name,
                "kind": "microservice" if is_microservice else kind_of(types),
                "path": "client-extensions/" + name,
                "types": types,
            })

    if os.path.isdir("modules"):
        for name in sorted(os.listdir("modules")):
            if os.path.isfile(os.path.join("modules", name, "bnd.bnd")):
                components.append({
                    "name": name,
                    "kind": "module",
                    "path": "modules/" + name,
                    # Option 1: modules are consumed as source at this tag and
                    # compiled by PaaS CI against the accelerator's DXP version.
                    "consumedAs": "source",
                })

    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, text=True,
        check=True).stdout.strip()

    json.dump({
        "schema": 1,
        "repository": os.environ.get("GITHUB_REPOSITORY", os.path.basename(os.getcwd())),
        "tag": tag,
        "commit": commit,
        "builtWith": product,
        "components": components,
    }, sys.stdout, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
