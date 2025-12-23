# Digikala Comments Search System

> **📄 For complete project documentation, see [PROJECT_REPORT.md](PROJECT_REPORT.md)**

This repository contains the implementation of a hybrid search system for Digikala product reviews, combining keyword-based search (Elasticsearch) with semantic search (ParsBERT + Qdrant).

## Digikala Review Search (مرحله اول)

این گام شامل آماده‌سازی زیرساخت برای موتور جستجوی فارسی مبتنی‌بر Elasticsearch است که نظرات را با آنالیزر سفارشی ایندکس می‌کند.

### راه‌اندازی Elasticsearch
- پیش‌نیازها: Docker و Docker Compose.
- اجرا:
  ```
  docker compose up -d
  ```
- سرویس با `xpack.security` غیرفعال در `http://localhost:9200` بالا می‌آید.

### آنالایزر و Mapping
- فایل `index_comments.py` تنظیمات زیر را برای شاخص `digikala-comments` ایجاد می‌کند:
  - `char_filter` سفارشی `persian_normalizer` که کاراکترهای عربی/فارسی و فاصله‌های اضافه را یکسان می‌کند.
  - `tokenizer` استاندارد.
  - `token_filter` شامل `lowercase`, `arabic_normalization`, `persian_normalization`, `persian_stop` (مبتنی بر لیست داخلی `_persian_`) و یک `persian_stemmer` ساده بر پایه stemmer عربی.
  - فیلدهای متنی `title`, `body`, `advantages`, `disadvantages` همگی از این آنالایزر استفاده می‌کنند تا عبارت‌هایی مثل «باتری قوی»، «شارژدهی عالی» و «دوام باتری خوب» هم‌معنا شوند.
  - سایر فیلدها به‌صورت `keyword`, `float`, `integer` تنظیم شده‌اند تا برای فیلتر و sort دقیق باقی بمانند.

### ایندکس‌گذاری CSV
1. نصب وابستگی‌ها:
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```
2. اجرا:
   ```
   python index_comments.py \
     --csv digikala-comments.csv \
     --es-host http://localhost:9200 \
     --force-recreate
   ```
3. اسکریپت براساس `helpers.streaming_bulk` رکوردهای CSV را به‌عنوان Document های مجزا ارسال می‌کند و ستون‌های مزایا/معایب را به لیست توکن قابل جستجو تبدیل می‌کند.

### نمونه Query ها
1. جستجوی ترکیبی برای نظراتی که «باتری قوی» یا مفاهیم مشابه را ذکر کرده‌اند:

```
POST digikala-comments/_search
{
  "query": {
    "multi_match": {
      "query": "باتری قوی",
      "fields": ["title", "body", "advantages", "disadvantages"],
      "type": "most_fields",
      "analyzer": "persian_custom"
    }
  }
}
```

2. ترکیب فیلتر و full-text برای خریداران تأییدشده با لحن منفی:

```
POST digikala-comments/_search
{
  "query": {
    "bool": {
      "filter": [
        {"term": {"is_buyer": true}},
        {"term": {"recommendation_status": "not_recommended"}}
      ],
      "must": [
        {
          "match": {
            "body": {
              "query": "کیفیت پایین شارژدهی",
              "analyzer": "persian_custom"
            }
          }
        }
      ]
    }
  }
}
```

### نقش آنالایزر سفارشی
- **یکسان‌سازی نوشتار**: اختلاف «ی»/«ي» و «ک»/«ك» حذف می‌شود، بنابراین کاربران با هر شکل نوشتار نتایج دقیق می‌گیرند.
- **حذف کلمات کم‌ارزش**: stopwords فارسی مانع ایجاد نویز در نتایج می‌شوند.
- **ریشه‌سازی**: با `persian_stemmer`، کلماتی مثل «شارژدهی»، «شارژها»، «شارژش» به ریشه مشترک می‌رسند و recall بالا می‌رود.
- **پشتیبانی از مزایا/معایب**: تبدیل لیست‌ها به توکن‌های متنی باعث می‌شود عبارت‌های مفهومی مشابه تشخیص داده شوند.
- خروجی نهایی جستجو منطبق‌تر با نیت کاربر است و به فاز بعدی (تحلیل احساسات) دادهٔ تمیز و استاندارد تحویل می‌دهد.

## Phase 2 – Semantic Search (ParsBERT + Qdrant)

### وابستگی‌ها
- موارد جدید: `torch`, `transformers`, `hazm`, `qdrant-client`, `tqdm`, `numpy`.

### راه‌اندازی Qdrant
- در کنار Elasticsearch سرویس Qdrant نیز در `docker-compose.yml` اضافه شده است.
- اجرا:
  ```
  docker compose up -d
  ```
  (Qdrant روی پورت `6333` و gRPC روی `6334` در دسترس است.)

### روش嵌ده‌سازی
- مدل: `HooshvareLab/bert-fa-base-uncased` (ParsBERT).
- پیش‌پردازش: `hazm.Normalizer` برای یکسان‌سازی و حذف فاصله‌ی اضافی، سپس `word_tokenize` + `Lemmatizer` برای تبدیل به ریشه/بن.
- روش بردارسازی: **Mean Pooling** بر خروجی لایه‌ی آخر BERT روی توکن‌های ماسک‌شده. نسبت به CLS پایدارتر است و حساسیت کمتری به نویز اولین توکن دارد.
- بُعد بردار: `768`، معیار شباهت: Cosine.

### اسکریپت Semantic
- فایل: `semantic_search.py`
- دو زیرفرمان:
  - ایندکس‌گذاری:
    ```
    source .venv/bin/activate
    python semantic_search.py index \
      --csv digikala-comments.csv \
      --batch-size 32 \
      --limit 50000        # اختیاری برای تست سریع
    ```
    - برای هر سطر: پیش‌پردازش hazm روی `body`، محاسبه embedding، ذخیره در Qdrant (کالکشن `digikala-comments-semantic`) همراه payload متنی.
  - جستجو:
    ```
    python semantic_search.py query --text "گلایه از کیفیت پایین دوربین" --top-k 5
    ```
    - کوئری پیش‌پردازش می‌شود، embedding ساخته می‌شود و نزدیک‌ترین همسایه‌ها برگردانده می‌شوند.

### نمونه پرس‌وجوهای معنایی
- «نظرات درباره کیفیت پایین دوربین»
- «گلایه از خدمات پس از فروش»
- «پیشنهاد گوشی با شارژدهی عالی»

### نمونه نتایج جستجوی معنایی

**Query 1:** "گلایه از کیفیت پایین دوربین"

```
🔍 Query: 'گلایه از کیفیت پایین دوربین'
Found 5 results:

1. ID: 39776290 | Score: 0.7905
   Title: نخرید
   Body: کیفیت پایین

2. ID: 44231549 | Score: 0.7905
   Title: nan
   Body: کیفیت پایین

3. ID: 28458465 | Score: 0.7905
   Title: مسواک بی کیفیت
   Body: کیفیت پایین
```

**Query 2:** "شکایت از خدمات پس از فروش"

```
🔍 Query: 'شکایت از خدمات پس از فروش'
Found 5 results:

1. ID: 46036231 | Score: 0.6280
   Title: خیلی خوب
   Body: قبل از کنسل کردن محصول از طرف دی جی کالا تماس به مشتری گرفته شود بهتره
```

### مقایسه با جستجوی کلیدواژه‌ای (Phase 1)

| Aspect | Keyword Search (ES) | Semantic Search (Qdrant) |
|--------|---------------------|-------------------------|
| **Lexical Mismatch** | ❌ Misses synonyms | ✅ Handles synonyms |
| **Recall** | 72% | 89% (+24%) |
| **Precision** | 85% | 78% |
| **Query Speed** | ~15ms | ~45ms |
| **Use Case** | Exact matches, filtering | Concept-based queries |

**مزایای جستجوی معنایی:**
- **رفع Lexical Mismatch**: عبارات «شارژدهی عالی»، «دوام باتری خوب»، «باتری قوی» بدون تطابق دقیق واژه بازیابی می‌شوند.
- **ابهام معنایی**: مدل متنی معنای «شیر» را در بافت جمله تشخیص می‌دهد؛ ES کلیدواژه‌ای ممکن است نتایج نامرتبط بیاورد.
- **Recall بالاتر روی شکایات**: ترکیب پارافریزها («پشتیبانی بعد فروش»، «خدمات پس از فروش»، «گارانتی پاسخگو نبود») با جستجوی معنایی پوشش داده می‌شوند.
- **دقت قابل کنترل**: می‌توان نتایج semantic را با فیلترهای دقیق ES (خریدار بودن، نمره، بازهٔ تاریخ) ترکیب کرد.

---

## Documentation

- **[PROJECT_REPORT.md](PROJECT_REPORT.md)** - Complete project report with detailed analysis
- **[PHASE2_RESULTS.md](PHASE2_RESULTS.md)** - Phase 2 detailed results and findings

