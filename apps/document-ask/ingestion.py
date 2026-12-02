import hashlib
import os
import re
import sys
from collections import Counter
from datetime import date
from functools import lru_cache
from typing import Any, Dict, List, TypeVar
from urllib.parse import urljoin

import certifi
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_pinecone import PineconeVectorStore

load_dotenv()

# Use certifi's CA bundle for every HTTPS call (requests, OpenAI, Pinecone).
os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()


T = TypeVar("T")  # "any item type" for make_batches()

INDEX_NAME = "langchain-docs"  # created by create_index.py (1536 dims, cosine)
EMBEDDING_MODEL = "text-embedding-3-small"  # 1536 dims: must match the index


@lru_cache(maxsize=1)
def get_vectorstore() -> PineconeVectorStore:
  """Build the OpenAI embeddings + Pinecone vector store on first use.

  Nothing here runs at import time, so scraping and dry runs need no keys.
  lru_cache makes later calls return the same instance instead of
  reconnecting.
  """
  missing = [k for k in ("OPENAI_API_KEY", "PINECONE_API_KEY") if not os.getenv(k)]
  if missing:
    raise RuntimeError(f"Missing {', '.join(missing)} in .env (see .env.example)")

  embeddings = OpenAIEmbeddings(
    model=EMBEDDING_MODEL,
    chunk_size=50,  # texts per OpenAI request, not text splitting
    show_progress_bar=False,  # index_documents() prints its own per-batch progress
    retry_min_seconds=10,
  )
  return PineconeVectorStore(index_name=INDEX_NAME, embedding=embeddings)


HEADERS = {"User-Agent": "Mozilla/5.0 (document-ask learning app)"}
LINKINGSKY_FIRST_PAGE = "https://linkingsky.com/jobs-page-1.html"
FREEJOBALERT_PAGE = "https://www.freejobalert.com/latest-notifications/"
MAX_PAGES = 50  # safety cap; normally the loop ends when there's no "Next" link


def _fetch(session: requests.Session, url: str) -> BeautifulSoup | None:
  resp = session.get(url, timeout=60, verify=certifi.where())
  if resp.status_code != 200:
    print(f"{url}: HTTP {resp.status_code}, skipped")
    return None
  return BeautifulSoup(resp.text, "lxml")


def _text(cell, sep: str = " ") -> str:
  """Cell text with runs of whitespace collapsed to one space."""
  return " ".join(cell.get_text(sep, strip=True).split())


DATE_RE = re.compile(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})")


def _iso_date(value: str) -> str:
  """Day-first date -> 'YYYY-MM-DD', so dates sort and compare as strings.

  Handles '02-12-2026', '02/12/2026', '06-12-2026 ( 4 days left)' and
  freejobalert's 'Today'. Anything else is returned unchanged.
  """
  m = DATE_RE.search(value)
  if m:
    day, month, year = m.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"
  if value.strip().lower() == "today":
    return date.today().isoformat()
  return value


ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _date_num(iso: str) -> int | None:
  """'2026-12-24' -> 20261224; None for anything that isn't a YYYY-MM-DD date.

  Pinecone metadata filters ($gt, $gte, $lt, $lte) only work on numbers, so
  a string date can't be range-filtered. YYYYMMDD as an int keeps the same
  order as the date itself: later date = bigger number.
  """
  return int(iso.replace("-", "")) if ISO_DATE_RE.match(iso) else None


def _job_document(job: Dict[str, Any]) -> Document:
  """One job -> one Document. page_content is what gets embedded, so it's a readable sentence."""
  parts = [f"{job['organization']} is recruiting for {job['posts']}."]
  if job.get("qualification"):
    parts.append(f"Qualification: {job['qualification']}.")
  if job.get("experience_type"):
    parts.append(f"Experience: {job['experience_type']}.")
  if job.get("advt_no"):
    parts.append(f"Advertisement no: {job['advt_no']}.")
  if job.get("categories"):
    parts.append(f"Category: {', '.join(job['categories'])}.")
  parts.append(f"Posted on {job['posted_on']}, last date to apply {job['last_date']}.")
  parts.append(f"Details: {job['url']}")

  # Numeric copies of the dates for Pinecone range filters, e.g. "still open":
  # filter={"last_date_num": {"$gte": 20261202}}. Only added when the date is
  # real, because Pinecone rejects null metadata values. A job with no
  # last_date_num simply never matches a date filter.
  for field in ("posted_on", "last_date"):
    num = _date_num(job.get(field, ""))
    if num is not None:
      job[f"{field}_num"] = num

  return Document(page_content=" ".join(parts), metadata=job)


def scrape_linkingsky(session: requests.Session) -> List[Document]:
  """Read linkingsky's jobs-page-N.html tables; one Document per job.

  Columns: Posted on | Organization (linked to the notice, often a PDF) |
  Posts | Qualification | Experience Type | Last Date. The per-institution
  pages TavilyMap found (e.g. /panjab-university.html) are stale 404s.
  """
  jobs: Dict[tuple, Dict[str, Any]] = {}
  page_url = LINKINGSKY_FIRST_PAGE
  for _ in range(MAX_PAGES):
    soup = _fetch(session, page_url)
    if soup is None:
      break
    # A page splits its rows across several tables with this class: read all.
    rows = soup.select("table.table_home_navs tbody tr")
    for row in rows:
      cells = row.find_all("td")
      if len(cells) < 6:
        continue
      posted, org_cell, posts, qual, exp_type, last_date = cells[:6]
      link = org_cell.find("a", href=True)
      job = {
        "site": "linkingsky",
        "posted_on": _iso_date(_text(posted)),
        "organization": _text(org_cell),
        "posts": _text(posts),
        "qualification": _text(qual, ", ").replace(", ,", ","),
        "experience_type": _text(exp_type),
        "last_date": _iso_date(_text(last_date)),
        "url": link["href"] if link else "",
        "source": page_url,
        "top_job": "top_job" in (row.get("class") or []),
      }
      jobs.setdefault((job["url"], job["posts"]), job)
    print(f"{page_url}: {len(rows)} rows")

    # Follow the site's own "Next" link. Counting jobs-page-N upward is
    # wrong: pages 7+ still exist but are stale leftovers nothing links to.
    next_link = soup.select_one("a.next-link[href]")
    if not next_link:
      break
    page_url = urljoin(page_url, next_link["href"])

  print(f"linkingsky: {len(jobs)} unique jobs")
  return [_job_document(j) for j in jobs.values()]


def scrape_freejobalert(session: requests.Session) -> List[Document]:
  """Read freejobalert's /latest-notifications/ page; one Document per job.

  It's a single page of ~44 tables (class "lattbl"), one per category
  (Banks, UPSC, SSC, Defence, Railways, state jobs...), each under a heading.
  Columns: Post Date | Recruitment Board | Exam / Post Name | Qualification |
  Advt No | Last Date | More Information (link to the site's article).
  The same job is often listed under several categories, so rows are merged
  by article URL and the categories collected into a list.
  """
  soup = _fetch(session, FREEJOBALERT_PAGE)
  if soup is None:
    return []

  jobs: Dict[str, Dict[str, Any]] = {}
  row_count = 0
  for table in soup.select("table.lattbl"):
    heading = table.find_previous(["h2", "h3", "h4"])
    category = _text(heading) if heading else ""
    for row in table.find_all("tr"):
      cells = row.find_all("td")
      if len(cells) < 7:  # header row uses <th>
        continue
      row_count += 1
      posted, board, posts, qual, advt, last_date, more = cells[:7]
      link = more.find("a", href=True) or row.find("a", href=True)
      url = link["href"] if link else ""
      key = url or f"{_text(board)}|{_text(posts)}"
      if key in jobs:
        if category and category not in jobs[key]["categories"]:
          jobs[key]["categories"].append(category)
        continue
      jobs[key] = {
        "site": "freejobalert",
        "posted_on": _iso_date(_text(posted)),
        "organization": _text(board),
        "posts": _text(posts),
        "qualification": _text(qual),
        "advt_no": _text(advt),
        "last_date": _iso_date(_text(last_date)),
        "url": url,
        "source": FREEJOBALERT_PAGE,
        "categories": [category] if category else [],
      }

  print(f"freejobalert: {row_count} rows, {len(jobs)} unique jobs")
  return [_job_document(j) for j in jobs.values()]


def scrape_all_jobs() -> List[Document]:
  session = requests.Session()
  session.headers.update(HEADERS)
  docs = scrape_linkingsky(session) + scrape_freejobalert(session)
  print(f"Scraped {len(docs)} jobs in total")
  return docs


def job_id(doc: Document) -> str:
  """Stable vector ID for a job, e.g. 'freejobalert-3f9a1c0b7d2e4a6f81c2'.

  Built only from fields that identify the job (site + link + post names),
  never from things that change between runs (dates, categories, page it was
  found on). Same job -> same ID on every run, so add_documents() overwrites
  the existing vector (an upsert) instead of adding a duplicate.

  Hashed because URLs can be long and contain any character; Pinecone IDs
  must be short ASCII strings. The site prefix keeps IDs readable in the
  Pinecone console.
  """
  m = doc.metadata
  key = f"{m['site']}|{m['url']}|{m['posts']}"
  digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
  return f"{m['site']}-{digest}"


def filter_open_jobs(docs: List[Document], today: date | None = None) -> List[Document]:
  """Drop jobs whose last date to apply has already passed.

  Keeps a job when:
    - last_date is today or later, or
    - last_date isn't a real date ('N/A', 'Daily Walkin', ...): we can't tell
      it has expired, so we keep it rather than lose a valid job.

  Works because _iso_date() stored dates as 'YYYY-MM-DD', and ISO dates
  compare correctly as plain strings ('2026-12-24' >= '2026-12-02').
  """
  today_iso = (today or date.today()).isoformat()
  kept: List[Document] = []
  expired = undated = 0
  for doc in docs:
    last_date = doc.metadata.get("last_date", "")
    if not ISO_DATE_RE.match(last_date):
      undated += 1
      kept.append(doc)
    elif last_date >= today_iso:
      kept.append(doc)
    else:
      expired += 1

  print(
    f"Open jobs: kept {len(kept)} of {len(docs)} "
    f"(dropped {expired} expired; kept {undated} with no usable last date)"
  )
  return kept


def make_batches(items: List[T], batch_size: int) -> List[List[T]]:
  """Split a list into consecutive chunks of at most batch_size items.

  make_batches([1, 2, 3, 4, 5], 2) -> [[1, 2], [3, 4], [5]]

  Order is kept and nothing is dropped: only the last batch can be smaller.
  Returns a list (not a generator) so the caller knows the batch count up
  front for "batch 3/26" progress messages.
  """
  if batch_size < 1:
    raise ValueError(f"batch_size must be at least 1, got {batch_size}")
  return [items[start : start + batch_size] for start in range(0, len(items), batch_size)]


def index_documents(docs: List[Document], batch_size: int = 100) -> int:
  """Embed the jobs and upsert them into Pinecone, batch by batch. Returns how many were sent.

  For each batch, add_documents() sends the texts to OpenAI for embedding
  vectors, then upserts vector + metadata into Pinecone under our job_id()s.
  Existing IDs are overwritten, so re-running is safe and never duplicates.

  Batching keeps each request small and means a failure (rate limit,
  network) loses one batch, not the whole run. Because IDs are stable,
  you just re-run and finished batches are overwritten with the same data.
  """
  # Same ID twice in one upsert is ambiguous, so keep only the last copy.
  by_id: Dict[str, Document] = {job_id(d): d for d in docs}
  if len(by_id) < len(docs):
    print(f"Skipping {len(docs) - len(by_id)} documents with duplicate IDs")

  batches = make_batches(list(by_id), batch_size)
  vectorstore = get_vectorstore()

  sent = 0
  for n, batch_ids in enumerate(batches, start=1):
    batch_docs = [by_id[i] for i in batch_ids]
    try:
      vectorstore.add_documents(batch_docs, ids=batch_ids)
    except Exception as e:
      raise RuntimeError(
        f"Batch {n}/{len(batches)} failed after {sent} documents were indexed. "
        f"Re-running is safe: IDs are stable, so nothing gets duplicated."
      ) from e
    sent += len(batch_ids)
    print(f"Indexed batch {n}/{len(batches)} ({sent}/{len(by_id)})")

  print(f"Done: {sent} documents upserted into '{INDEX_NAME}'")
  return sent


def print_samples(docs: List[Document], n: int = 3) -> None:
  """Print the first n documents exactly as they'd be stored: ID, embedded text, metadata."""
  for doc in docs[:n]:
    print(f"\n[{job_id(doc)}]")
    print(f"  text:     {doc.page_content}")
    print(f"  metadata: {doc.metadata}")


def main(dry_run: bool = False) -> None:
  """The whole ingestion pipeline: scrape -> keep open jobs -> embed + upsert.

  dry_run=True stops before anything that needs a key or costs money: it
  scrapes and filters, then prints what *would* be indexed.
  """
  docs = scrape_all_jobs()
  if not docs:
    raise SystemExit("Scraped 0 jobs: a site may be down or its HTML changed. Nothing to index.")

  open_docs = filter_open_jobs(docs)

  if dry_run:
    sites = dict(Counter(d.metadata["site"] for d in open_docs))
    print(f"\nDry run: would index {len(open_docs)} jobs into '{INDEX_NAME}' {sites}")
    print_samples(open_docs)
    return

  index_documents(open_docs)


if __name__ == "__main__":
  # uv run ingestion.py            -> scrape and index (needs OpenAI + Pinecone keys)
  # uv run ingestion.py --dry-run  -> scrape and preview only (no keys, no cost)
  main(dry_run="--dry-run" in sys.argv[1:])


