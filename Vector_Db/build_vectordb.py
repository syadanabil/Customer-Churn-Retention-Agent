"""
build_vectordb.py - Member 2 (Vector DB tool)

Reads the policy documents in vector_db/docs/, splits them into chunks at the
"## " headings, embeds each chunk with sentence-transformers and stores the
chunks with their metadata in a persistent ChromaDB collection.

Usage:
    python vector_db/build_vectordb.py            # build the database
    python vector_db/build_vectordb.py --dry-run  # only show the chunks (no libraries needed)

Re-running the script rebuilds the collection from scratch, so it is safe to
run again after editing a document.
"""

import argparse
import re
from pathlib import Path

# ---------------------------------------------------------------------------
# Settings (shared with vector_tool.py - keep them in sync)
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DOCS_DIR = BASE_DIR / "docs"
CHROMA_DIR = BASE_DIR.parent / "chroma_store"
COLLECTION_NAME = "horizon_policies"

# bge-small-en-v1.5 reads up to 512 tokens per chunk. The popular
# all-MiniLM-L6-v2 stops at 256 tokens, so the end of our longer chunks
# would be silently ignored when embedding.
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"

MAX_WORDS = 380   # about 500 tokens; longer sections are split by paragraph
MIN_WORDS = 15    # drop tiny chunks that carry no information

OFFER_ID_IN_HEADING = re.compile(r"\[(OFF_[A-Z0-9_]+)\]")


# ---------------------------------------------------------------------------
# 1. Reading a document
# ---------------------------------------------------------------------------
def parse_front_matter(text):
    """Split the '---' header from the body. Returns (metadata dict, body)."""
    meta = {}
    if text.startswith("---"):
        _, header, body = text.split("---", 2)
        for line in header.strip().splitlines():
            if ":" in line:
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip()
        return meta, body.strip()
    return meta, text.strip()


# ---------------------------------------------------------------------------
# 2. Chunking
# ---------------------------------------------------------------------------
def split_into_sections(body):
    """Split a Markdown body at every '## ' heading.
    Returns a list of (heading, section_text). Text before the first '## '
    (the '# Title' and intro) gets the heading 'Introduction'."""
    sections = []
    heading, lines = "Introduction", []
    for line in body.splitlines():
        if line.startswith("## "):
            sections.append((heading, "\n".join(lines).strip()))
            heading, lines = line[3:].strip(), []
        elif line.startswith("# "):
            continue  # document title is added to every chunk instead
        else:
            lines.append(line)
    sections.append((heading, "\n".join(lines).strip()))
    return [(h, t) for h, t in sections if t]


def split_long_section(text, max_words=MAX_WORDS):
    """Keep a section whole if it is short enough, otherwise group its
    paragraphs into pieces of at most max_words words."""
    if len(text.split()) <= max_words:
        return [text]
    pieces, current = [], []
    for paragraph in text.split("\n\n"):
        if current and len(" ".join(current + [paragraph]).split()) > max_words:
            pieces.append("\n\n".join(current))
            current = []
        current.append(paragraph)
    if current:
        pieces.append("\n\n".join(current))
    return pieces


def chunk_document(path):
    """Turn one Markdown file into a list of chunk dicts:
    {id, text, metadata: {source, doc_type, title, section, offer_id, chunk_index}}"""
    meta, body = parse_front_matter(path.read_text(encoding="utf-8"))
    title = meta.get("title", path.stem)
    chunks = []
    for heading, section_text in split_into_sections(body):
        match = OFFER_ID_IN_HEADING.search(heading)
        offer_id = match.group(1) if match else "general"
        for piece in split_long_section(section_text):
            if len(piece.split()) < MIN_WORDS:
                continue
            # Title + heading at the top of each chunk gives the embedding
            # context, e.g. "Discount Rules > Discounts for long-term customers"
            text = f"{title} > {heading}\n\n{piece}"
            index = len(chunks)
            chunks.append({
                "id": f"{path.stem}__{index:02d}",
                "text": text,
                "metadata": {
                    "source": path.name,
                    "doc_type": meta.get("doc_type", "unknown"),
                    "title": title,
                    "section": heading,
                    "offer_id": offer_id,
                    "chunk_index": index,
                },
            })
    return chunks


def load_all_chunks(docs_dir=DOCS_DIR):
    files = sorted(docs_dir.glob("*.md"))
    if not files:
        raise FileNotFoundError(f"No .md files found in {docs_dir}")
    chunks = []
    for path in files:
        chunks.extend(chunk_document(path))
    return chunks


# ---------------------------------------------------------------------------
# 3. Embedding and storing
# ---------------------------------------------------------------------------
def build_collection(chunks):
    # Imported here so --dry-run works without the libraries installed
    import chromadb
    from sentence_transformers import SentenceTransformer

    print(f"Loading embedding model {EMBEDDING_MODEL} ...")
    model = SentenceTransformer(EMBEDDING_MODEL)
    texts = [c["text"] for c in chunks]
    # normalize -> vectors of length 1, so cosine distance works well
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=True)

    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    try:
        client.delete_collection(COLLECTION_NAME)  # rebuild from scratch
    except Exception:
        pass  # collection did not exist yet
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine", "embedding_model": EMBEDDING_MODEL},
    )
    collection.add(
        ids=[c["id"] for c in chunks],
        documents=texts,
        embeddings=embeddings.tolist(),
        metadatas=[c["metadata"] for c in chunks],
    )
    print(f"Stored {collection.count()} chunks in '{COLLECTION_NAME}' at {CHROMA_DIR}")


# ---------------------------------------------------------------------------
# 4. Summary
# ---------------------------------------------------------------------------
def print_summary(chunks):
    print(f"{'id':<32} {'doc_type':<20} {'offer_id':<26} {'words':>5}  section")
    print("-" * 110)
    for c in chunks:
        m = c["metadata"]
        print(f"{c['id']:<32} {m['doc_type']:<20} {m['offer_id']:<26} "
              f"{len(c['text'].split()):>5}  {m['section'][:40]}")
    print(f"\nTotal chunks: {len(chunks)}")


def main():
    parser = argparse.ArgumentParser(description="Build the Horizon Telecom policy vector DB")
    parser.add_argument("--dry-run", action="store_true",
                        help="only chunk the documents and print a summary")
    args = parser.parse_args()

    chunks = load_all_chunks()
    print_summary(chunks)
    if not args.dry_run:
        build_collection(chunks)


if __name__ == "__main__":
    main()