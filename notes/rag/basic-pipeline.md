# Basic RAG pipeline

> RAG has two halves: indexing turns documents into searchable vectors ahead of time, and at question time the question finds the closest chunks, which are given to the LLM next to the question.

## Why it matters

An LLM only knows what was in its training data, and it can't cite a source. RAG (retrieval-augmented generation) lets it answer from your own documents without retraining. Instead of hoping the model remembers, you look up the relevant text and put it in the prompt. Nearly every "chat with your docs" product is this pipeline with extra steps added.

## How it works

The pipeline has two stages that share one embedding model and one vector database.

```text
DATA INDEXING (offline, run once or whenever documents change)

  Documents ──► Text chunks ──► Vector embeddings ──► Vector DB
  (loading)     (splitting)     (embedding)          (storing)

DATA RETRIEVAL & GENERATION (online, run for every question)

  User query ──► Query embedding ──► Vector DB ──► Top-K chunks ─┐
       │                             (retrieval)                 ▼
       └──────────────────────────────────────────────────────► LLM ──► Response
                                                              (generation)
```

### Stage 1: data indexing

1. **Data loading.** Read the source documents (text files, PDFs, web pages, Notion, and so on) into plain text plus metadata such as the file name or URL.
2. **Data splitting.** Cut each document into chunks of a few hundred to a thousand or so characters, usually with some overlap. A chunk is what search returns, so it must be small enough to be about one thing and big enough to make sense alone. See [Chunking strategies](chunking-strategies.md).
3. **Data embedding.** Send each chunk to an embedding model, which returns a vector (a list of numbers, such as 1536 for OpenAI `text-embedding-3-small`). Texts with similar meaning get vectors that are close together.
4. **Data storing.** Save each vector in a vector database (Pinecone, Qdrant, Chroma, pgvector) together with the chunk text and its metadata. The index's dimension must match the embedding model's output size.

### Stage 2: retrieval and generation

1. **Embed the query.** The user's question is embedded with **the same model** used for the chunks. A different model puts vectors in a different space, and the distances mean nothing.
2. **Retrieval.** The vector DB returns the top-K chunks closest to the query vector (by cosine similarity, for example). K is usually 3 to 10.
3. **Generation.** The LLM gets a prompt with two inputs: the retrieved chunks as context, and the original question (the arrow that skips past the vector DB in the diagram). It is told to answer from that context.
4. **Response.** The answer goes back to the user, ideally with the sources of the chunks it used.

Indexing is the slow, batch part; retrieval and generation have to be fast because a user is waiting.

## Example

Indexing a single blog post into Pinecone with LangChain (the setup in [`apps/rag-project`](../../apps/rag-project/)):

```python
# Stage 1: indexing
docs = TextLoader("mediumblog1.txt").load()                                  # loading
chunks = CharacterTextSplitter(chunk_size=1000, chunk_overlap=100).split_documents(docs)  # splitting
embeddings = OpenAIEmbeddings(model="text-embedding-3-small")               # 1536 dimensions
PineconeVectorStore.from_documents(chunks, embeddings, index_name=INDEX_NAME)  # embedding + storing

# Stage 2: retrieval and generation
store = PineconeVectorStore(index_name=INDEX_NAME, embedding=embeddings)
top_k = store.similarity_search("What is a vector database?", k=3)          # embeds query, retrieves
context = "\n\n".join(c.page_content for c in top_k)
answer = llm.invoke(f"Answer using only this context:\n{context}\n\nQuestion: What is a vector database?")
```

The prompt the LLM actually sees:

```text
Answer using only this context:
<chunk 1: "A vector database stores embeddings and finds the nearest ones...">
<chunk 2: "...">
<chunk 3: "...">

Question: What is a vector database?
```

## Gotchas

- **Same embedding model on both sides.** Re-embedding documents with a new model means rebuilding the whole index.
- **Index dimension must match the model.** A 1536-dimension index rejects 768-dimension vectors from another model.
- **Bad retrieval cannot be fixed by the LLM.** If the right chunk is not in the top-K, the model either says it doesn't know or makes something up. Most RAG quality problems are chunking or retrieval problems.
- **Tell the model to stay in the context** and to say when the answer is missing; otherwise it falls back on what it learned in training.
- **Stale index.** The pipeline only knows what was last indexed; changed documents must be re-loaded, re-split and re-embedded.
- **Top-K is a trade-off.** Too few chunks miss the answer; too many add noise and tokens (cost, latency).

## Revise

Questions to answer from memory when coming back to this note.

1. What are the four steps of indexing, in order, and what does each produce?
2. Why must the query be embedded with the same model as the chunks?
3. Why does the original question go to the LLM as well as to the vector DB?
4. Which stage runs offline and which runs per request, and why does that matter?
5. If answers are wrong, how would you tell whether retrieval or generation is at fault?
6. What breaks if you switch from a 1536-dimension embedding model to a 768-dimension one?

## See also

- App: [rag-project](../../apps/rag-project/) (LangChain + Pinecone, in progress)
- Diagram: none yet (the "Basic RAG Pipeline" screenshot is redrawn as text above)
- Sources: [Chunking strategies for RAG](chunking-strategies.md)
