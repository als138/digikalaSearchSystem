#!/usr/bin/env python3
"""
Bulk indexes Digikala review comments into Elasticsearch with a custom Persian analyzer.
"""

from __future__ import annotations

import argparse
import ast
import csv
import itertools
import logging
import os
from typing import Iterable, Iterator

from elasticsearch import Elasticsearch, helpers


INDEX_NAME = "digikala-comments"

LOGGER = logging.getLogger("indexer")

ANALYZER_SETTINGS = {
    "analysis": {
        "char_filter": {
            "persian_normalizer": {
                "type": "mapping",
                "mappings": [
                    "ي => ی",
                    "ك => ک",
                    "‌ => ",  # zero-width non-joiner
                    "ــ => ",
                ],
            }
        },
        "filter": {
            "persian_stop": {
                "type": "stop",
                "stopwords": ["_persian_"],
            },
            "persian_normalization": {
                "type": "persian_normalization",
            },
            "persian_stemmer": {
                "type": "stemmer",
                "language": "arabic",
            },
        },
        "analyzer": {
            "persian_custom": {
                "type": "custom",
                "char_filter": ["html_strip", "persian_normalizer"],
                "tokenizer": "standard",
                "filter": [
                    "lowercase",
                    "arabic_normalization",
                    "persian_normalization",
                    "persian_stop",
                    "persian_stemmer",
                ],
            }
        },
    }
}

MAPPING = {
    "dynamic": "strict",
    "properties": {
        "id": {"type": "keyword"},
        "title": {"type": "text", "analyzer": "persian_custom"},
        "body": {"type": "text", "analyzer": "persian_custom"},
        "advantages": {"type": "text", "analyzer": "persian_custom"},
        "disadvantages": {"type": "text", "analyzer": "persian_custom"},
        "created_at": {"type": "keyword"},
        "rate": {"type": "float"},
        "recommendation_status": {"type": "keyword"},
        "is_buyer": {"type": "boolean"},
        "product_id": {"type": "keyword"},
        "likes": {"type": "integer"},
        "dislikes": {"type": "integer"},
        "seller_title": {"type": "keyword"},
        "seller_code": {"type": "keyword"},
        "true_to_size_rate": {"type": "float"},
    },
}


def read_csv(path: str) -> Iterator[dict]:
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            yield row


def parse_list_field(value: str | None) -> list[str]:
    if not value or value.lower() == "nan":
        return []
    try:
        parsed = ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return [value]
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item).strip()]
    return [str(parsed)]


def to_float(value: str | None) -> float | None:
    if value in (None, "", "nan"):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def to_int(value: str | None) -> int | None:
    if value in (None, "", "nan"):
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def document_generator(rows: Iterable[dict]) -> Iterator[dict]:
    for row in rows:
        row_id = row.get("id") or row.get("\ufeffid")
        if not row_id:
            LOGGER.warning("Skipping row without id: %s", row)
            continue
        doc = {
            "id": row_id,
            "title": row.get("title") or "",
            "body": row.get("body") or "",
            "advantages": parse_list_field(row.get("advantages")),
            "disadvantages": parse_list_field(row.get("disadvantages")),
            "created_at": row.get("created_at"),
            "rate": to_float(row.get("rate")),
            "recommendation_status": row.get("recommendation_status"),
            "is_buyer": row.get("is_buyer") in {"True", "true", "1"},
            "product_id": row.get("product_id"),
            "likes": to_int(row.get("likes")) or 0,
            "dislikes": to_int(row.get("dislikes")) or 0,
            "seller_title": row.get("seller_title"),
            "seller_code": row.get("seller_code"),
            "true_to_size_rate": to_float(row.get("true_to_size_rate")),
        }
        yield {
            "_index": INDEX_NAME,
            "_id": doc["id"],
            "_source": doc,
        }


def ensure_index(client: Elasticsearch, force: bool = False) -> None:
    if client.indices.exists(index=INDEX_NAME):
        if not force:
            LOGGER.info("Index %s already exists; skipping creation", INDEX_NAME)
            return
        LOGGER.info("Deleting existing index %s", INDEX_NAME)
        client.indices.delete(index=INDEX_NAME)

    settings = {
        "settings": {**ANALYZER_SETTINGS, "number_of_shards": 1, "number_of_replicas": 0},
        "mappings": MAPPING,
    }
    LOGGER.info("Creating index %s", INDEX_NAME)
    client.indices.create(index=INDEX_NAME, body=settings)


def bulk_index(client: Elasticsearch, csv_path: str, chunk_size: int = 1000) -> None:
    rows = read_csv(csv_path)
    actions = document_generator(rows)
    # streaming_bulk yields success flags we can aggregate for logging
    success = 0
    errors = 0
    for ok, _ in helpers.streaming_bulk(
        client, actions, chunk_size=chunk_size, raise_on_error=False
    ):
        if ok:
            success += 1
        else:
            errors += 1
    LOGGER.info("Bulk indexing finished: %s successes, %s errors", success, errors)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv",
        default="digikala-comments.csv",
        help="Path to the Digikala comments CSV file.",
    )
    parser.add_argument(
        "--es-host",
        default=os.environ.get("ES_HOST", "http://localhost:9200"),
        help="Elasticsearch endpoint.",
    )
    parser.add_argument(
        "--force-recreate",
        action="store_true",
        help="Drop and recreate the target index before indexing.",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=500,
        help="Number of documents per bulk request.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Python logging level (e.g. INFO, DEBUG).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))

    client = Elasticsearch(args.es_host)
    ensure_index(client, force=args.force_recreate)
    bulk_index(client, args.csv, chunk_size=args.chunk_size)


if __name__ == "__main__":
    main()

