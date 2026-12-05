#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Export the patched layer trees described by the Arm v2.3 kas files."""

import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import yaml


ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".work/wrynose-layers"
SERIES = {
    "meta-arm": "arm-zena-css/yocto/kas/zena-css-bsp.yml",
    "meta-secure-core": "sw-ref-stack/yocto/kas/secure-sign.yml",
}


def export_layer(name, config, revision, temp):
    repo = ROOT / "layers" / name
    patches = yaml.safe_load((ROOT / config).read_text())["repos"][name]["patches"]
    paths = [ROOT / p["repo"] / p["path"] for p in patches.values()]

    def git(cwd, *args, env=None):
        return subprocess.check_output(["git", "-C", cwd, *args], env=env, text=True).strip()

    if (git(repo, "rev-parse", "--show-toplevel") != str(repo)
            or git(repo, "rev-parse", "HEAD") != revision):
        raise SystemExit(f"{repo}: expected release revision {revision}; update the submodule")
    digest = hashlib.sha256(revision.encode())
    for patch in paths:
        digest.update(hashlib.sha256(patch.read_bytes()).digest())
    dest = CACHE / f"{name}-{digest.hexdigest()}"
    if not dest.exists():
        staging = temp / name
        staging.mkdir()
        git(staging, "init", "--quiet")
        git(staging, "fetch", "--quiet", "--no-tags", "--depth=1", str(repo), revision)
        git(staging, "checkout", "--quiet", "--detach", "FETCH_HEAD")
        git(staging, "apply", "--index", *paths)
        # Keep the patched revision visible to BitBake's layer provenance output.
        date = git(staging, "show", "-s", "--format=%cI", "HEAD")
        env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
        for role in ("AUTHOR", "COMMITTER"):
            env[f"GIT_{role}_NAME"] = "Apollo layer setup"
            env[f"GIT_{role}_EMAIL"] = "apollo-layers@localhost"
        git(staging, "-c", "core.hooksPath=/dev/null", "commit", "--quiet", "--no-gpg-sign",
            "-m", "Apply Arm release layer patches", env=env)
        staging.rename(dest)
    return dest


def main():
    pins = yaml.safe_load((ROOT / "sw-ref-stack/yocto/kas/repos.pinned.yml").read_text())
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / ".lock").open("a") as lock, TemporaryDirectory(dir=CACHE) as temp:
        fcntl.flock(lock, fcntl.LOCK_EX)
        temp = Path(temp)
        prepared = {}
        for name, config in SERIES.items():
            revision = pins["overrides"]["repos"][name]["commit"]
            prepared[name] = export_layer(name, config, revision, temp)
        for name, dest in prepared.items():
            link = CACHE / name
            if not link.is_symlink() or link.readlink() != Path(dest.name):
                new_link = temp / (name + ".link")
                new_link.symlink_to(dest.name)
                new_link.replace(link)


if __name__ == "__main__":
    main()
