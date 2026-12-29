"""Deux conteneurs, un volume : ce que l'un produit, l'autre le retrouve ; ce qui est supprimé ne revient pas."""
import sys, types
import pytest
from studio import config, storage


class Vol:
    """Volume Modal simulé : mêmes appels que l'API réelle."""
    F = {}
    def batch_upload(s, force=False):
        class B:
            def __enter__(b): return b
            def __exit__(b, *a): pass
            def put_file(b, src, dst): Vol.F[dst.lstrip("/")] = open(src, "rb").read()
        return B()
    def read_file(s, p):
        if p not in Vol.F: raise FileNotFoundError(p)
        yield Vol.F[p]
    def remove_file(s, p, recursive=False):
        p = p.lstrip("/"); K = [k for k in Vol.F if k == p or recursive and k.startswith(p + "/")]
        if not K: raise FileNotFoundError(p)
        for k in K: del Vol.F[k]


def test_partage_et_suppression(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "modal", types.SimpleNamespace(Volume=types.SimpleNamespace(from_name=lambda *a, **k: Vol()))); monkeypatch.setattr(storage, "VOLUME", "v")
    A, B = tmp_path / "a", tmp_path / "b"; f = A / "projects/p1/x.wav"; f.parent.mkdir(parents=True); f.write_bytes(b"son")
    monkeypatch.setattr(storage, "DATA", A); storage.push(f); monkeypatch.setattr(storage, "DATA", B); g = storage.ensure(B / "projects/p1/x.wav"); assert g.read_bytes() == b"son"
    storage.remove(B / "projects/p1", folder=True); storage.remove(B / "projects/p1", folder=True); g.unlink(); assert not storage.ensure(g).exists() and not list(B.rglob("*.part"))
    with pytest.raises(ValueError): storage.ensure(tmp_path / "ailleurs.wav")
