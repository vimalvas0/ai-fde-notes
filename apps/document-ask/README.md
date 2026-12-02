# LangChain Documentation Helper

## Run

Put `OPENAI_API_KEY` and `PINECONE_API_KEY` in `.env` (see `.env.example`), then:

```bash
uv run streamlit run app.py
```

Opens a chat UI at http://localhost:8501. Each answer has a **Sources** expander listing the retrieved job listings.
