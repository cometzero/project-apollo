import subprocess

import pytest

from scripts.setup import prepare_wrynose_layers as layers


@pytest.mark.parametrize(
    ("name", "tree"),
    [
        ("meta-arm", "6a333eb9e16e83d7321fe83133551ae9afbe8b25"),
        ("meta-secure-core", "f2205ea357a9f197bd49dff29a40f5d4770feb35"),
    ],
)
def test_export_matches_release_kas_tree(name, tree, tmp_path, monkeypatch):
    repo = layers.ROOT / "layers" / name
    monkeypatch.setattr(layers, "CACHE", tmp_path)
    layers.main()
    link = tmp_path / name
    def rev(repo, obj):
        return subprocess.check_output(["git", "rev-parse", obj], cwd=repo, text=True).strip()

    assert rev(link, "HEAD^{tree}") == tree
    assert rev(link, "HEAD^") == rev(repo, "HEAD")
    subprocess.run(["git", "diff", "--exit-code", "HEAD", "--"], cwd=link, check=True)

    inode = link.lstat().st_ino
    layers.main()
    assert link.lstat().st_ino == inode
    subprocess.run(["git", "diff", "--exit-code", "HEAD", "--"], cwd=repo, check=True)
