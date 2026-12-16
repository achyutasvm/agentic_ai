"""Settings shared by the ingest script and the search script."""
from pathlib import Path

# Some corporate networks inspect HTTPS. The OS trusts the proxy's certificate but Python's
# own certificate list does not, so the model download fails. truststore makes Python use the
# macOS keychain instead. (Verification stays ON.)
import truststore
truststore.inject_into_ssl()

# Hugging Face's "Xet" download backend is blocked (403) by the proxy; use plain HTTPS downloads.
import os
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = PROJECT_ROOT / "docs" / "part_A"
QDRANT_PATH = PROJECT_ROOT / "stores" / "qdrant_data"   # local Qdrant folder (no server, no account); generated, not in git

COLLECTION = "contracts"

# A small, free embedding model that fastembed downloads once and runs on your laptop.
# It turns text into a list of 384 numbers that represents its meaning.
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
