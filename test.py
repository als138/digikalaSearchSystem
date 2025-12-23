from elasticsearch import Elasticsearch

es = Elasticsearch("http://localhost:9200")

resp = es.search(
    index="digikala-comments",
    query={
        "match": {"body": "گوشی با باتری قوی"}
    },
    size=3
)

print(resp)
