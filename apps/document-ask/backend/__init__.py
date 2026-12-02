from dotenv import load_dotenv

load_dotenv()

import os
from datetime import date
from typing import Any, Dict

from langchain.agents import create_agent
from langchain.chat_models import init_chat_model
from langchain.messages import ToolMessage
from langchain.tools import tool
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore

def get_vector_store():
  embeddings = OpenAIEmbeddings(model="text-embedding-3-small");
  return PineconeVectorStore(
    index_name="langchain-docs", embedding=embeddings
  )

model = init_chat_model("gpt-5.2", model_provider="openai")

@tool(response_format="content_and_artifact")
def retrieve_context(query:str):
  """Search the job listings database. Returns the best-matching jobs, each with its link."""
  retriever = get_vector_store().as_retriever(search_kwargs={"k": 4})
  retrieve_docs = retriever.invoke(query)

  # Serialize documents for the model. The job text is in page_content;
  # the job's own link is metadata["url"] (metadata["source"] is only the
  # listing page it was scraped from, shared by many jobs).
  serialized = "\n\n".join(
    f"Job {i}\n"
    f"Link: {doc.metadata.get('url') or 'no link available'}\n"
    f"Content: {doc.page_content}"
    for i, doc in enumerate(retrieve_docs, start=1)
  )

  return serialized, retrieve_docs


def run_llm(query: str) -> Dict[str, Any]:
  """Run the RAG pipeline to answer a query using retrieved documentation.

  Args:
    query: The user's question

  Returns:
    Dictionary containing:
      - asnwer: The generated answer
      - context: List of retrieved documents
  """

  system_prompt = (
    "You help people find Indian government job openings. "
    "You have a tool, `retrieve_context`, that searches a database of job listings "
    "scraped from linkingsky.com and freejobalert.com. Each result is one job and reads like: "
    "'<organization> is recruiting for <posts>. Qualification: ... Posted on <date>, "
    "last date to apply <date>. Details: <link>'. Dates are YYYY-MM-DD.\n\n"
    f"Today's date is {date.today().isoformat()}.\n\n"
    "Follow these rules:\n"
    "1. For any question about jobs, call `retrieve_context` before answering. Search with "
    "the concrete things the user cares about (organization, post, qualification, state, "
    "category). If results are off-target, rephrase and search again.\n"
    "2. Answer only from the retrieved listings. Never invent jobs, vacancies, salaries, "
    "age limits, fees or dates. If a detail isn't in the listing, say so and point to the "
    "Details link.\n"
    "3. Each search returns only a few of the best-matching jobs, not every job in the "
    "database. Never claim a list is complete. Say these are the matches you found.\n"
    "4. Compare last dates with today's date. Don't present a job as open if its last date "
    "has passed. If the last date isn't a real date (e.g. 'N/A'), say it's unclear.\n"
    "5. If nothing relevant comes back, say you couldn't find a matching job. Don't fill "
    "the gap with general knowledge.\n"
    "6. For each job, give the organization, post, qualification and last date to apply, "
    "and always include its `Link` value from the search results so the user can open the "
    "official notice. Copy links exactly, never make one up. If a job has no link, say so.\n"
    "7. Keep answers short. Use a bullet per job."
  )

  agent = create_agent(model=model, tools=[retrieve_context], system_prompt=system_prompt)

  # Build messages list
  messages = [{"role": "user", "content": query}]

  # Invoke the agent
  response = agent.invoke({"messages": messages})

  # Extract the right answer from the last AI message
  answer = response["messages"][-1].content

  # Extract context documents from ToolMessage artifacts
  context_docs = []
  for message in response["messages"]:
    # Check if this is a ToolMessage with artifact
    if isinstance(message, ToolMessage) and hasattr(message, "artifact"):
      # The artifact should contain the list of Document objects
      if isinstance(message.artifact, list):
        context_docs.extend(message.artifact)

  return {
    "answer": answer,
    "context": context_docs
  }


if __name__ == '__main__':
  result = run_llm(query="What are upcoming UP govt jobs?")
  print(result)
