import numpy as np


def encode_vector(vec: np.ndarray) -> bytes:
    """Serialize a 1D float32 numpy vector into raw bytes."""
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    return arr.tobytes()


def decode_vector(raw: bytes) -> np.ndarray:
    """Deserialize raw bytes back into a 1D float32 numpy vector."""
    return np.frombuffer(raw, dtype=np.float32).copy()


def cosine_similarities(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Compute cosine similarities mapped cleanly into [0.0, 1.0]."""
    if matrix.size == 0 or matrix.shape[0] == 0:
        return np.zeros(0, dtype=np.float32)

    q = np.asarray(query_vec, dtype=np.float32).reshape(-1)
    q_norm = float(np.linalg.norm(q))
    if q_norm == 0.0:
        return np.zeros(matrix.shape[0], dtype=np.float32)
    q = q / q_norm

    mat = np.asarray(matrix, dtype=np.float32)
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    safe_norms = np.where(norms == 0.0, 1.0, norms)
    mat_norm = mat / safe_norms

    sims = mat_norm @ q
    # Cosine similarity is in [-1, 1]; clamp negatives to 0 for intuitive requirement scores
    return np.clip(sims, 0.0, 1.0).astype(np.float32)
