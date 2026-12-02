"""Load a text file, split it into chunks, embed them and upsert them into Pinecone.

    uv run ingestion.py --dry-run     # load + split + embed 1 chunk, no Pinecone (no key needed)
    uv run ingestion.py --limit 3     # upsert only the first 3 chunks
    uv run ingestion.py               # full run
"""

import argparse
import os
import time

from dotenv import load_dotenv
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import CharacterTextSplitter

load_dotenv()

SOURCE_FILE = "mediumblog1.txt"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # 384-dim vectors, must match create_index.py
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 200


def step(name: str, started: float) -> float:
    now = time.perf_counter()
    print(f"  {name} took {now - started:.2f}s")
    return now


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="skip Pinecone; embed one chunk to check the model")
    parser.add_argument("--limit", type=int, help="only use the first N chunks")
    args = parser.parse_args()

    t = time.perf_counter()

    print(f"Loading {SOURCE_FILE}")
    # TextLoader reads plain text directly; UnstructuredLoader was much slower to import and run for a .txt file.
    documents = TextLoader(SOURCE_FILE, encoding="utf-8").load()
    t = step("load", t)

    print("Splitting")
    splitter = CharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = splitter.split_documents(documents)
    if args.limit:
        chunks = chunks[: args.limit]
    sizes = [len(c.page_content) for c in chunks]
    print(f"  {len(chunks)} chunks, {min(sizes)}-{max(sizes)} chars")
    t = step("split", t)

    print(f"Loading embedding model {EMBEDDING_MODEL} (downloads ~130 MB on the first run)")
    # Imported here so --help and errors above stay fast.
    from langchain_community.embeddings import FastEmbedEmbeddings

    # Keep the model next to the app; the default cache is in the system temp folder and can get wiped.
    embeddings = FastEmbedEmbeddings(model_name=EMBEDDING_MODEL, cache_dir=".cache/fastembed")
    t = step("model load", t)

    if args.dry_run:
        vector = embeddings.embed_query(chunks[0].page_content)
        t = step("embed 1 chunk", t)
        print(f"\nDry run: vector has {len(vector)} dims. First chunk:\n---\n{chunks[0].page_content[:300]}\n---")
        return

    print(f"Upserting {len(chunks)} chunks into Pinecone index '{os.environ['INDEX_NAME']}'")
    from langchain_pinecone import PineconeVectorStore

    PineconeVectorStore.from_documents(
        chunks,
        embeddings,
        index_name=os.environ["INDEX_NAME"],
        # Fixed ids: re-running overwrites the same vectors instead of adding duplicates.
        ids=[f"{SOURCE_FILE}-{i}" for i in range(len(chunks))],
    )
    step("embed + upsert", t)
    print("Finished")


if __name__ == "__main__":
    main()
