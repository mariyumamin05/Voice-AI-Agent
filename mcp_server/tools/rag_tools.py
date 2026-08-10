import os
import glob
import chromadb
from chromadb.utils import embedding_functions
os.environ["HF_HUB_OFFLINE"] = "1"
KB_PATH = os.path.join(
    os.path.dirname(__file__), "..", "rag_data", "knowledge_base"
)
CHROMA_PATH = os.path.join(
    os.path.dirname(__file__), "..", "chroma_store"
)

embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
    model_name="all-MiniLM-L6-v2"
)

client = chromadb.PersistentClient(path=CHROMA_PATH)
collection = client.get_or_create_collection(
    name="knowledge_base",
    embedding_function=embedding_fn
)


def build_index():
    """Reads all .txt/.md files in knowledge_base/ and loads them into ChromaDB.
    Run this once whenever you add/change documents."""
    files = glob.glob(os.path.join(KB_PATH, "*.txt")) + glob.glob(os.path.join(KB_PATH, "*.md"))

    if not files:
        print(f"No documents found in {KB_PATH}")
        return

    ids, documents = [], []
    for i, filepath in enumerate(files):
        with open(filepath, "r", encoding="utf-8") as f:
            content = f.read()
        # Simple chunking: split into ~500 character pieces
        chunks = [content[j:j+500] for j in range(0, len(content), 500)]
        for k, chunk in enumerate(chunks):
            ids.append(f"{os.path.basename(filepath)}_{k}")
            documents.append(chunk)

    collection.upsert(ids=ids, documents=documents)
    print(f"Indexed {len(documents)} chunks from {len(files)} file(s).")


def search_knowledge_base(query: str, n_results: int = 3):
    """Searches the knowledge base and returns the most relevant chunks."""
    try:
        results = collection.query(query_texts=[query], n_results=n_results)
        matches = results.get("documents", [[]])[0]
        if not matches:
            return {"status": "success", "results": [], "message": "No relevant information found."}
        return {"status": "success", "results": matches}
    except Exception as e:
        return {"status": "error", "error": str(e)}


if __name__ == "__main__":
    build_index()
    test_result = search_knowledge_base("test query here")
    print(test_result)