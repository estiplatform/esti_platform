"""Meaning-based matching with a small model that runs on this computer. It only ranks suggestions: it never sets a price or a quantity."""
import threading

import numpy as np

from .store import ROOT

MODEL, CACHE = "BAAI/bge-small-en-v1.5", ROOT / ".tools" / "embed"
_lock, _model, _seen = threading.Lock(), None, {}


def vectors(texts):
    """Unit vectors, one row per text. None if the model was never downloaded: callers then fall back to matching words."""
    global _model
    with _lock:
        if _model is None:
            try:
                from fastembed import TextEmbedding
                _model = TextEmbedding(MODEL, cache_dir=str(CACHE), local_files_only=True)  # never goes online
            except Exception:
                _model = False
        if _model is False:
            return None
        new = [t for t in dict.fromkeys(texts) if t not in _seen]
        for t, v in zip(new, _model.embed(new)):
            _seen[t] = v
        return np.array([_seen[t] for t in texts])


if __name__ == "__main__":  # run once by npm install
    from fastembed import TextEmbedding
    TextEmbedding(MODEL, cache_dir=str(CACHE))
