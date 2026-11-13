# 006 · Deep dive: Feature engineering

> Optional companion to [the lesson](README.md). Read one section per sitting (~10 min each).
> Every section ends with a **Drill**: a small change to `exercise/features.py` (or a new test in `test_lesson.py`, using the `m` fixture and `make_customers`) that you can check with `uv run pytest 2-intermediate/006-feature-engineering`.

Contents:
1. [Fit on train, transform everything](#1-fit-on-train-transform-everything)
2. [Missing values](#2-missing-values)
3. [Categories and unseen values](#3-categories-and-unseen-values)
4. [Text features](#4-text-features)
5. [Timestamps](#5-timestamps)
6. [Target leakage](#6-target-leakage)

---

## 1. Fit on train, transform everything

### Every transform is a tiny model
Each step in `Preprocessor` has learned state, and that state is part of the model just as much as the weights are:

| Step | Learned in `fit` | Used in `transform` |
|---|---|---|
| `fit_median_imputer` | one median per column | fill NaNs |
| standardizing in `Preprocessor.fit` | `self.mean`, `self.std` | `(x − mean) / std` |
| `fit_categories` | the category list (fixes column order) | one-hot columns |
| `build_vocabulary` | word → column index | bag-of-words columns |

### Train/serve skew
The most expensive feature bugs are not in training code but in the **gap** between training and serving: the offline pipeline is written in pandas, the online one is rewritten in Java, and one of them rounds, lowercases or orders columns differently. Predictions are then subtly wrong with no error anywhere. Defences:
- One code path for both. Ship the fitted preprocessor with the model (lesson 005's "ship the pipeline").
- A **parity test**: run a few logged production rows through the training pipeline and compare with what the server computed.
- Version the learned state alongside the model weights.

### Rows must be independent at transform time
`transform` should treat each row on its own. If a row's features depend on which other rows are in the batch (a batch median, a batch mean), a single-row API request and a nightly batch get different predictions for the same customer. The lesson's question 1 is one case of this.

### Scaling and simple numeric transforms

| Transform | When | Note |
|---|---|---|
| Standardize | linear models, k-NN, neural nets | trees don't need it |
| `np.log1p(x)` | skewed non-negative values (spend, counts) | compresses the long tail |
| Clipping at percentiles | heavy outliers | fit the percentiles on train |
| Ratios (`spend / tenure`) | when the relationship is a rate | guard the zero denominator |
| Binning | step-like effects, or to make a linear model non-linear | `KBinsDiscretizer` |

**Drill:** add a test using `make_customers` that fits a `Preprocessor`, transforms the whole test set into `Z_te`, then transforms just one row (`num_te[3:4]`, `plan_te[3:4]`, `text_te[3:4]`) and asserts it equals `Z_te[3:4]`. Then add `Preprocessor.state()` returning a JSON-serializable dict (medians, mean, std as lists; categories; vocab) and a `Preprocessor.from_state(d)` classmethod, and test that a round trip through `json.dumps` / `json.loads` gives identical transforms.

---

## 2. Missing values

### Why it's missing matters
Statisticians name three cases:

| Mechanism | Meaning | Example | Consequence |
|---|---|---|---|
| MCAR (completely at random) | missingness unrelated to anything | a sensor drops packets randomly | simple imputation is fine |
| MAR (at random, given observed data) | explained by other columns | older users skip the email field | imputation using other columns works |
| MNAR (not at random) | depends on the missing value itself, or the label | high earners hide income; churners skip `spend` | the **fact** of missingness is a signal |

`make_customers` is the MNAR case: `spend` goes missing more often for churners. The indicator column lets a linear model use that directly.

### Imputation options

| Strategy | Pros | Cons |
|---|---|---|
| Median (the exercise) | robust to outliers, cheap | shrinks variance, ignores other columns |
| Mean | cheap | pulled by outliers |
| Constant (e.g. 0 or −1) + indicator | explicit | the constant must not look like a real value to linear models |
| `KNNImputer`, `IterativeImputer` | uses other columns | slower; `IterativeImputer` is still marked experimental |
| Native NaN support | no imputation step | only some models (`HistGradientBoosting*`, and trees and forests in recent versions) |

### scikit-learn equivalents and their defaults
`SimpleImputer(strategy="median", add_indicator=True)` is close to `impute`, with two differences worth knowing:
- It adds indicator columns **only for features that had missing values during `fit`** (the `MissingIndicator` default `features="missing-only"`). Your `impute` always adds one per feature, so the output width never depends on the training data. A column that was always present in training but goes missing in production gets no indicator from scikit-learn.
- A column that is **entirely** NaN in training is dropped with a warning, which changes the output width.

### Gotchas
- `np.nanmedian` on an all-NaN column returns `nan` and warns "All-NaN slice encountered". Your `impute` would then "fill" NaN with NaN. Decide on a fallback.
- Missing values are not always NaN: `""`, `"N/A"`, `-1`, `0`, `9999` and `1970-01-01` are all common sentinels. Convert them to NaN before anything else.
- Impute after splitting. A median computed on all rows is a mild leak (lesson 005, section 3).

**Drill:** change `fit_median_imputer` so an all-NaN column gets a median of 0.0 with no warning. Test it inside `warnings.catch_warnings()` with `warnings.simplefilter("error")`, and check that `m.impute` then returns no NaN. Then add a test that `m.impute(X_test, medians)` equals `np.hstack([SimpleImputer(strategy="median").fit(X_train).transform(X_test), MissingIndicator(features="all").fit(X_train).transform(X_test)])` on the data from `test_imputer_uses_training_medians`.

---

## 3. Categories and unseen values

### Encodings compared

| Encoding | Columns | Good for | Watch out |
|---|---|---|---|
| Integer codes (`pro=2`) | 1 | trees (sort of), true ordinal data (`S < M < L`) | invents an order for linear models |
| One-hot (the exercise) | one per category | linear models, few categories | width explodes with high cardinality |
| One-hot with an "other" bucket | top categories + 1 | long tails | pick the cut-off on train |
| Target encoding | 1 (per class) | high cardinality | leaks unless cross-fitted (`TargetEncoder`, 1.3+) |
| Hashing (`FeatureHasher`) | fixed, chosen | huge or open vocabularies | collisions; columns are not interpretable |
| Learned embeddings | small, dense | very high cardinality in neural nets | needs lots of data |

### One-hot and collinearity
The one-hot columns of a category always sum to 1 (for known values), which duplicates the intercept. Unregularized linear regression then has no unique solution (lesson 002, section 6). Regularized models (scikit-learn's `LogisticRegression` default) are fine. `OneHotEncoder(drop="first")` removes the redundancy, but then an unseen value encodes the same as the dropped category, which is worse than all zeros. Keep every column when unseen values are possible.

### scikit-learn's version
```python
from sklearn.preprocessing import OneHotEncoder

enc = OneHotEncoder(handle_unknown="ignore", sparse_output=False)  # unseen -> all zeros
enc.fit([[v] for v in plans_train])      # 2-D input: one column
enc.categories_                          # sorted, like fit_categories
```

`sparse_output` was called `sparse` before scikit-learn 1.2. Since 1.1, `min_frequency` and `max_categories` group rare values into one "infrequent" column, and `handle_unknown="infrequent_if_exist"` sends unseen values there too.

### Unseen values are an operational event
All zeros keeps the service up, but the model has never seen that input pattern, so its prediction for those rows is a guess. Count unseen values per column in production and alert when the rate jumps (lesson 012). A new plan launched by marketing is a reason to retrain, not just to not crash.

**Drill:** add a `min_count: int = 1` argument to `fit_categories`. Categories seen fewer than `min_count` times in training are replaced by one `"__other__"` category, and `one_hot_encode` should map any value not in the list to `"__other__"` when that category exists (all zeros otherwise). Test that with `["pro", "pro", "basic", "basic", "enterprise"]` and `min_count=2`, the categories are `["__other__", "basic", "pro"]` and both `"enterprise"` and `"trial"` land in the `"__other__"` column. Also check that the default behaviour still matches `OneHotEncoder(handle_unknown="ignore", sparse_output=False)` on `test_one_hot_handles_unseen_categories`'s data.

---

## 4. Text features

### Bag of words is a sparse matrix
Each document becomes a vector of word counts, almost all zeros. With a 50,000-word vocabulary, 1 million documents as a dense float64 array would take 400 GB. scikit-learn's `CountVectorizer` returns a `scipy.sparse` CSR matrix that stores only the non-zeros, and linear models accept it directly. The exercise's dense `np.zeros` is fine only for small vocabularies.

### TF-IDF: downweight common words
Words like "the" appear everywhere and carry little information. TF-IDF scales each count by how rare the word is across documents. scikit-learn's default (`smooth_idf=True`):

```
df(t)   = number of training documents containing t
idf(t)  = ln( (1 + n) / (1 + df(t)) ) + 1
tfidf   = count(t, d) · idf(t), then each row is scaled to unit L2 norm
```

The IDF values are learned state: fit them on train, like the vocabulary.

### Choices that change the vocabulary

| Choice | Lesson's version | `CountVectorizer` default |
|---|---|---|
| Token pattern | `\w+` (any word, including "a" and "I") | `(?u)\b\w\w+\b`: two or more characters, so "a" and "I" are dropped |
| Lowercasing | yes | yes (`lowercase=True`) |
| Rare-word cut-off | `min_count`: total occurrences | `min_df`: number of **documents** containing the word |
| Common-word cut-off | none | `max_df` (none by default) |
| n-grams | single words | `ngram_range=(1, 1)`; `(1, 2)` adds pairs like "not good" |

Bigrams matter for sentiment: with single words, "not good" and "good" differ only by "not". Stop-word lists are a trap for the same reason: many lists contain "not".

### Unknown words and vocabulary drift
`bag_of_words` ignores words outside the vocabulary, so a new product name or slang term is invisible until you retrain. `HashingVectorizer` has no vocabulary at all: it hashes each token to one of a fixed number of columns, so it is stateless and never sees "unknown" words, at the cost of collisions and uninterpretable columns. Embeddings (lesson 009) replace all of this when meaning matters more than exact words.

**Drill:** add `fit_idf(bow)` returning the smoothed IDF vector and `tfidf(bow, idf)` returning the L2-normalized rows. Test on the docs from `test_text_features` (with `vocab = m.build_vocabulary(docs)`) that `tfidf(m.bag_of_words(docs, vocab), fit_idf(...))` matches `TfidfVectorizer(token_pattern=r"\w+", vocabulary=vocab).fit_transform(docs).toarray()`. Guard the zero-norm row (a document with no known words) and test it returns zeros, not NaN.

---

## 5. Timestamps

### Raw time is almost never the feature
Epoch seconds grow forever. A model trained on 2024 values extrapolates when it sees 2025 values, and the number has no notion of "Monday" or "evening". Derive features instead:

| Feature | Captures |
|---|---|
| Hour of day, day of week | daily and weekly cycles |
| Month, day of year | seasonality (needs several years of data to learn) |
| `days_since_signup`, `days_since_last_login` | age and recency, usually the strongest |
| Is weekend / holiday | calendar effects (holidays need a lookup table) |
| Counts in a window (`logins_last_7d`) | recent activity |

### Cyclical encoding
Hour 23 and hour 0 are one hour apart, but as numbers they are 23 apart. Map a cycle of length P onto a circle:

```
x_sin = sin(2π · h / P)      x_cos = cos(2π · h / P)
```

Now 23:00 and 01:00 are close in (sin, cos) space, about 0.52 apart, while 23:00 and 12:00 are nearly opposite, about 1.98 apart. Trees handle raw hour fine (they can split anywhere), so this matters most for linear models and neural nets. One-hot hour (24 columns) is the other common choice.

### numpy datetime arithmetic
```python
ts = np.array(["2024-03-04T23:00", "2024-03-05T01:00"], dtype="datetime64[s]")
hour = (ts - ts.astype("datetime64[D]")).astype("timedelta64[h]").astype(int)  # [23, 1]
weekday = (ts.astype("datetime64[D]").astype(int) + 3) % 7   # Monday = 0; 1970-01-01 was a Thursday
```

### Gotchas
- **Time zones.** "Hour of day" in UTC is the wrong cycle for users in Tokyo. Convert to the user's local time first, and remember daylight saving makes some local days 23 or 25 hours long.
- **As-of time.** `days_since_last_login` must be computed relative to the **prediction** moment, not "now" when you build the training set. Computing it as of today for a row labelled last year leaks the future (section 6).
- **Split by time** for anything with timestamps (lesson 003).

**Drill:** add `time_features(ts)` that takes a `datetime64[s]` array and returns an `(n, 4)` array: hour sin, hour cos, weekday sin, weekday cos. Test that the encoded distance between 23:00 and 01:00 on consecutive days is smaller than between 23:00 and 12:00, that every row has `sin² + cos² = 1` for both pairs, and that `2024-03-04` (a Monday) gives weekday angle 0 (sin 0, cos 1).

---

## 6. Target leakage

### The core question: when is this value known?
For each feature, find the timestamp at which its value becomes available, and compare with the moment you will make the prediction. If it can be after, it leaks. Typical cases:

| Domain | Leaky feature | Why |
|---|---|---|
| Churn | `refund_issued`, `cancellation_reason` | written during or after churn |
| Credit | `collections_contact_count` | collections start after missed payments |
| Medicine | `discharge_code`, a drug given to treat the condition | recorded after diagnosis |
| Any | an ID or row order correlated with the label | data was sorted or batched by outcome |
| Any | aggregates computed over the full history | include events after the prediction time |

The fix is **point-in-time correct** feature building: every feature for a row is computed from data as it existed at that row's prediction time. Feature stores exist largely to make this automatic.

### What `suspicious_features` catches, and what it misses
A single-feature ROC-AUC measures how well the column **ranks** the classes, so it catches leaks that are monotonic in the label. It misses:
- **Non-monotonic leaks.** A column near 0 for positives and near ±3 for negatives has an AUC near 0.5 but separates the classes perfectly. A depth-2 decision tree on that one column finds it.
- **Leaks spread over several columns,** each weak alone.
- **Columns with NaN:** `roc_auc_score` raises `ValueError` on NaN input, so the check crashes on the raw data you most want to scan.
- **Categorical IDs,** where the leak is in which ID, not its numeric value.

A constant column gives exactly 0.5, which is correct: it carries no information.

### After you find one
Don't just drop the column and move on. Ask how it got there: the same process (a join on the wrong date, a field filled in later) has often leaked into other columns more subtly. Check the remaining top features with the same "when is it known?" question.

**Drill:** make `suspicious_features` skip NaNs (score each column on its non-missing rows only) and add a test with a leak column that is 10% NaN. Then add `suspicious_features_tree(X, y, threshold=0.95)` that scores each column by the mean 5-fold ROC-AUC of `DecisionTreeClassifier(max_depth=2)` on that column alone. Test it with `leak2 = np.where(y == 1, rng.normal(0, 0.1, 500), rng.choice([-3, 3], 500) + rng.normal(0, 0.1, 500))`: the original function must miss it, the tree version must flag it, and neither may flag the `honest` column from `test_suspicious_features_catches_leaks`.

---

## Further reading
- [scikit-learn: Preprocessing data](https://scikit-learn.org/stable/modules/preprocessing.html)
- [scikit-learn: Imputation of missing values](https://scikit-learn.org/stable/modules/impute.html)
- [scikit-learn: Text feature extraction](https://scikit-learn.org/stable/modules/feature_extraction.html#text-feature-extraction)
- [scikit-learn: Column transformer with mixed types (example)](https://scikit-learn.org/stable/auto_examples/compose/plot_column_transformer_mixed_types.html)
- [numpy: Datetimes and timedeltas](https://numpy.org/doc/stable/reference/arrays.datetime.html)
- [Kaufman et al. (2012): Leakage in data mining, ACM TKDD](https://doi.org/10.1145/2382577.2382579)

Back to [the lesson](README.md).
