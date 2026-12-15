import os

# Tests never download the model. `make e2e` covers the real one.
os.environ["RAG_EMBEDDER"] = "hashing"
