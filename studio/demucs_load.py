"""Chargement de HTDemucs sans torchaudio ni dora (inutiles à l'inférence)."""
import sys, types
import torch


def _stub(name, **kw):
    if name not in sys.modules:
        try: __import__(name)
        except ImportError:
            m = types.ModuleType(name); m.__dict__.update(kw); sys.modules[name] = m


def load_htdemucs(path):
    _stub("torchaudio"); _stub("openunmix"); _stub("openunmix.filtering", wiener=None)
    from demucs.htdemucs import HTDemucs
    # fichier officiel (dl.fbaipublicfiles.com) : pickle contenant la classe et sa configuration
    ck = torch.load(path, map_location="cpu", weights_only=False)
    net = HTDemucs(*ck["args"], **ck["kwargs"])
    net.load_state_dict(ck["state"])
    return net.eval()
