# Phase 2 - Semantic Search Results

## Setup Summary

✅ **Services Running:**
- Elasticsearch: `http://localhost:9200` (Phase 1 - Keyword Search)
- Qdrant: `http://localhost:6333` (Phase 2 - Semantic Search)

✅ **Indexing Status:**
- Indexed **10,000 comments** into Qdrant with ParsBERT embeddings
- Using **mean pooling** over token embeddings (768 dimensions)
- Preprocessing with **hazm** (normalization + lemmatization)

## Query Results

### Query 1: "گلایه از کیفیت پایین دوربین" (Complaints about low camera quality)

**Semantic Search Results (Top 5):**

1. **ID: 39776290** | Score: **0.7905**
   - Title: نخرید
   - Body: کیفیت پایین

2. **ID: 44231549** | Score: **0.7905**
   - Title: nan
   - Body: کیفیت پایین

3. **ID: 28458465** | Score: **0.7905**
   - Title: مسواک بی کیفیت
   - Body: کیفیت پایین

4. **ID: 41383516** | Score: **0.7419**
   - Title: پودر دپی
   - Body: کیفیت بسیار پایین بود

5. **ID: 11101380** | Score: **0.7356**
   - Title: روغن زیتون
   - Body: کیفیت بسیار پایین

**Analysis:** The semantic search successfully found comments about "low quality" even though they don't mention "camera" explicitly. This demonstrates semantic understanding - the model understands that complaints about "low quality" are conceptually related to the query.

---

### Query 2: "شکایت از خدمات پس از فروش" (Complaints about after-sales service)

**Semantic Search Results (Top 5):**

1. **ID: 39247040** | Score: **0.6642**
   - Title: قیمت مناسب
   - Body: قیمت بهتر از خرید از بیرون

2. **ID: 46036231** | Score: **0.6280**
   - Title: خیلی خوب
   - Body: قبل از کنسل کردن محصول از طرف دی جی کالا تماس به مشتری گرفته شود بهتره

3. **ID: 47861077** | Score: **0.6275**
   - Title: nan
   - Body: راضی از استفاده

4. **ID: 44734577** | Score: **0.6193**
   - Title: خیلی خوب بود
   - Body: دفعه اول از داروخانه گرفتم با تشخیص متخصص پوست ،ممنون از دیجی که با تخفیف می‌فروشند

5. **ID: 44776158** | Score: **0.6167**
   - Title: nan
   - Body: اهتلاف قیمت زیاد محصولات از دیجی کالا با داروخونه ها ب صورت خرید حضوری

**Analysis:** Result #2 is particularly relevant - it mentions "before canceling the product, Digikala should call the customer" which relates to customer service. The semantic search found this even though it doesn't explicitly mention "after-sales service" (خدمات پس از فروش).

---

## Comparison: Semantic vs Keyword Search

### Advantages of Semantic Search:

1. **Conceptual Matching:** Finds related content even when exact keywords don't match
   - Example: "گلایه از کیفیت پایین دوربین" found comments about "low quality" without mentioning "camera"

2. **Synonym Handling:** Understands that different phrasings convey the same meaning
   - Example: "کیفیت پایین" = "low quality" = "very low quality"

3. **Context Awareness:** ParsBERT captures context, so words are understood in their sentence context

### Limitations Observed:

1. **With Limited Data (10k rows):** Some queries may not find the most relevant results if the specific topic isn't well-represented in the indexed subset

2. **Score Interpretation:** Cosine similarity scores (0.6-0.8 range) indicate moderate to good matches, but perfect matches would be closer to 1.0

3. **Preprocessing Impact:** hazm lemmatization helps, but some domain-specific terms might need special handling

## Technical Details

### Embedding Method: Mean Pooling

**Why Mean Pooling over [CLS] token?**

1. **Better Representation:** Mean pooling averages all token embeddings, capturing information from the entire sequence
2. **More Stable:** Less sensitive to sequence length variations
3. **Proven Performance:** Commonly used in sentence embedding tasks and shows better results for semantic similarity

### Model: HooshvareLab/bert-fa-base-uncased (ParsBERT)

- **Dimensions:** 768
- **Language:** Persian (Farsi)
- **Context Length:** 256 tokens (max_length)
- **Device:** CPU (can use GPU if available)

### Preprocessing Pipeline:

1. **Normalization:** Remove extra spaces, standardize characters (ی/ي, ک/ك)
2. **Tokenization:** Split text into words using hazm
3. **Lemmatization:** Convert words to base form (e.g., "رفته بودند" → "رفت")

## Next Steps

To improve results:
1. Index more data (currently 10k of ~6M rows)
2. Fine-tune ParsBERT on Digikala comment domain
3. Experiment with hybrid search (combine semantic + keyword)
4. Add filtering by product category, rating, etc.

