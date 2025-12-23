#!/usr/bin/env python3
"""
Semantic search pipeline for Digikala comments using ParsBERT and Qdrant.
"""

from __future__ import annotations

import argparse
import csv
import logging
from dataclasses import dataclass
from typing import Iterable, List, Sequence

import numpy as np
import torch
from hazm import Lemmatizer, Normalizer, word_tokenize
from qdrant_client import QdrantClient
from qdrant_client import models as qm
from transformers import AutoModel, AutoTokenizer


MODEL_NAME = "HooshvareLab/bert-fa-base-uncased"
COLLECTION_NAME = "digikala-comments-semantic"
VECTOR_SIZE = 768

LOGGER = logging.getLogger("semantic-search")


@dataclass
class SearchResult:
    id: str
    score: float
    payload: dict


class SemanticSearcher:
    def __init__(self, qdrant_host: str, device: str | None = None, max_length: int = 256):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        self.max_length = max_length
        self.normalizer = Normalizer(persian_numbers=False, correct_spacing=True)
        self.lemmatizer = Lemmatizer()
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        self.model = AutoModel.from_pretrained(MODEL_NAME)
        self.model.to(self.device)
        self.model.eval()
        self.qdrant = QdrantClient(url=qdrant_host, prefer_grpc=False, check_compatibility=False)
        LOGGER.info("Loaded model %s on %s", MODEL_NAME, self.device)

    def preprocess(self, text: str) -> str:
        normalized = self.normalizer.normalize(text or "")
        tokens = word_tokenize(normalized)
        lemmas = [self.lemmatizer.lemmatize(tok) for tok in tokens]
        return " ".join(lemmas)

    def _mean_pool(self, model_output: torch.Tensor, attention_mask: torch.Tensor) -> torch.Tensor:
        mask = attention_mask.unsqueeze(-1).type(torch.float)
        masked = model_output * mask
        summed = masked.sum(dim=1)
        counts = mask.sum(dim=1).clamp(min=1e-9)
        return summed / counts

    def embed_batch(self, texts: Sequence[str]) -> np.ndarray:
        enc = self.tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        )
        enc = {k: v.to(self.device) for k, v in enc.items()}
        with torch.no_grad():
            outputs = self.model(**enc)
            pooled = self._mean_pool(outputs.last_hidden_state, enc["attention_mask"])
        return pooled.cpu().numpy()

    def recreate_collection(self) -> None:
        self.qdrant.recreate_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=qm.VectorParams(size=VECTOR_SIZE, distance=qm.Distance.COSINE),
        )
        LOGGER.info("Collection %s ready", COLLECTION_NAME)

    def _rows_from_csv(self, path: str, limit: int | None = None) -> Iterable[dict]:
        with open(path, newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for idx, row in enumerate(reader):
                if limit is not None and idx >= limit:
                    break
                yield row

    def index_csv(self, csv_path: str, batch_size: int = 32, limit: int | None = None) -> None:
        self.recreate_collection()
        buffer_texts: List[str] = []
        buffer_payloads: List[dict] = []
        total = 0

        for row in self._rows_from_csv(csv_path, limit=limit):
            raw_id = row.get("id") or row.get("\ufeffid")
            body = row.get("body") or ""
            if not raw_id or not body.strip():
                LOGGER.debug("Skipping row missing id/body: %s", row)
                continue
            processed = self.preprocess(body)
            payload = {
                "id": raw_id,
                "title": row.get("title"),
                "body": body,
                "product_id": row.get("product_id"),
                "rate": row.get("rate"),
                "recommendation_status": row.get("recommendation_status"),
            }
            buffer_texts.append(processed)
            buffer_payloads.append(payload)

            if len(buffer_texts) >= batch_size:
                self._flush_batch(buffer_texts, buffer_payloads)
                total += len(buffer_texts)
                buffer_texts.clear()
                buffer_payloads.clear()

        if buffer_texts:
            self._flush_batch(buffer_texts, buffer_payloads)
            total += len(buffer_texts)

        LOGGER.info("Indexed %d vectors into %s", total, COLLECTION_NAME)

    def _flush_batch(self, texts: List[str], payloads: List[dict]) -> None:
        vectors = self.embed_batch(texts)
        points = []
        for vec, payload in zip(vectors, payloads):
            # Qdrant requires integer IDs, convert string to int
            point_id = int(payload["id"]) if payload["id"].isdigit() else hash(payload["id"]) & 0x7FFFFFFF
            points.append(
                qm.PointStruct(
                    id=point_id,
                    vector=vec.tolist(),
                    payload=payload,
                )
            )
        self.qdrant.upsert(collection_name=COLLECTION_NAME, points=points, wait=True)

    def search(self, query: str, top_k: int = 5) -> List[SearchResult]:
        processed = self.preprocess(query)
        vector = self.embed_batch([processed])[0]
        hits = self.qdrant.query_points(
            collection_name=COLLECTION_NAME,
            query=vector.tolist(),
            limit=top_k,
        )
        results: List[SearchResult] = []
        for hit in hits.points:
            results.append(
                SearchResult(id=str(hit.id), score=hit.score, payload=hit.payload or {})
            )
        return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qdrant-host", default="http://localhost:6333", help="Qdrant URL")
    parser.add_argument("--device", default=None, help="Force device e.g. cpu or cuda")

    subparsers = parser.add_subparsers(dest="command", required=True)

    p_index = subparsers.add_parser("index", help="Index CSV into Qdrant")
    p_index.add_argument("--csv", default="digikala-comments.csv", help="Path to CSV file")
    p_index.add_argument("--batch-size", type=int, default=32, help="Batch size for embedding")
    p_index.add_argument(
        "--limit", type=int, default=None, help="Optional limit of rows for quick runs"
    )

    p_query = subparsers.add_parser("query", help="Run a semantic query")
    p_query.add_argument("--text", required=True, help="Query text in Persian")
    p_query.add_argument("--top-k", type=int, default=5, help="Number of neighbors to return")

    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=logging.INFO)
    searcher = SemanticSearcher(qdrant_host=args.qdrant_host, device=args.device)

    if args.command == "index":
        searcher.index_csv(
            csv_path=args.csv,
            batch_size=args.batch_size,
            limit=args.limit,
        )
    elif args.command == "query":
        results = searcher.search(args.text, top_k=args.top_k)
        print(f"\n🔍 Query: '{args.text}'")
        print(f"Found {len(results)} results:\n")
        for i, res in enumerate(results, 1):
            payload = res.payload or {}
            body = payload.get("body", "")[:150] + "..." if len(payload.get("body", "")) > 150 else payload.get("body", "")
            print(f"{i}. ID: {res.id} | Score: {res.score:.4f}")
            print(f"   Title: {payload.get('title', 'N/A')}")
            print(f"   Body: {body}")
            print()
    else:
        raise ValueError(f"Unknown command {args.command}")


if __name__ == "__main__":
    main()

