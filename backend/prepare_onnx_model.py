"""Download and verify the pinned MiniLM ONNX deployment artifact.

This is a preparation-time tool. The API runtime does not use Hugging Face Hub
and never downloads model files. Run from ``backend`` after installing the
existing local requirements, then copy the ignored output into the deployment
image or a read-only model volume.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


MODEL_REPOSITORY = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "fa97f6e7cb1a59073dff9e6b13e2715cf7475ac9"
MODEL_ONNX_SHA256 = "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "models_cache" / "all-MiniLM-L6-v2-onnx"
ALLOWED_FILES = ["onnx/model.onnx", "tokenizer.json", "tokenizer_config.json", "config.json"]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as model_file:
        for block in iter(lambda: model_file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def prepare(output: Path) -> Path:
    """Download only runtime files from the immutable model revision and check it."""
    try:
        from huggingface_hub import snapshot_download
    except ImportError as error:
        raise RuntimeError("Install backend requirements.txt before model preparation.") from error

    snapshot_download(
        repo_id=MODEL_REPOSITORY,
        revision=MODEL_REVISION,
        local_dir=output,
        allow_patterns=ALLOWED_FILES,
    )
    model_path = output / "onnx" / "model.onnx"
    tokenizer_path = output / "tokenizer.json"
    if not model_path.is_file() or not tokenizer_path.is_file():
        raise RuntimeError("The pinned repository revision did not provide required runtime files.")
    if sha256_file(model_path) != MODEL_ONNX_SHA256:
        raise RuntimeError("The downloaded ONNX model checksum did not match the pinned artifact.")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output = prepare(args.output.expanduser().resolve())
    print(f"Verified model revision: {MODEL_REVISION}")
    print(f"Model artifact: {output / 'onnx' / 'model.onnx'}")
    print(f"Tokenizer artifact: {output / 'tokenizer.json'}")
    print("Model weights stay in the ignored models_cache directory and are not committed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
