# Build a newsletter recommendation model

This guide is a learning project for Gmail-Manal. You will build a small model that ranks newsletter senders you might want to unsubscribe from. You will compare it with the rule that already exists in `src/analytics.py`.

Nothing in this guide automatically unsubscribes you. The first version can be a local script and a CSV file; integrate it into the API or terminal dashboard only after the experiment works.

## 1. Decide what the result should look like

Imagine a table like this in the existing terminal dashboard:

| Sender | Messages | Read | Last email | Model score | Suggestion |
| --- | ---: | ---: | ---: | ---: | --- |
| Offers Daily | 30 | 7% | 2 days ago | 82% | Consider unsubscribing |
| Python Weekly | 12 | 83% | 5 days ago | 24% | Keep for now |
| Travel Notes | 5 | 40% | 12 days ago | 51% | Review |

These numbers and names are invented. The **model score** is the model's estimated probability that *you would label the sender* “consider unsubscribing.” An 82% score is not a measurement of how good the newsletter is, and a small model's probabilities may be poorly calibrated. Treat the score as a way to rank senders, not as a guaranteed percentage.

The suggestion is a human-readable interpretation of the score. For an initial display, you could use 70% or more for “consider unsubscribing,” below 30% for “keep for now,” and the middle for “review.” These are example thresholds, not proven values; choose them using validation data and your tolerance for bad recommendations. Alternatively, start with a ranked list and no thresholds.

**Do not show “consider subscribing”**: this project is analyzing senders that have already sent you newsletters, not discovering new subscriptions. “Keep” also does not mean you must keep a sender forever; your preferences can change.

## 2. Understand the goal and the vocabulary

You are trying to predict one answer for each newsletter sender:

- **Target or label:** your decision: `1` for “consider unsubscribing,” `0` for “keep.”
- **Features:** information available about that sender before making the decision, such as message count and read percentage.
- **Model:** a function that learns relationships between features and your labels and produces a score for new senders.
- **Training:** fitting that function using labeled examples.
- **Evaluation:** checking how well it ranks labeled examples that were withheld from training.

The model learns *your decisions*, not an objective definition of a good newsletter. You can label a sender “keep” even if you rarely read it.

## 3. Understand the baseline first

A **baseline** is a simple method you can compare your model against. It answers: “Does ML improve on what I can already do without ML?” You are not training anything when you run a baseline.

The existing `Analytics.identify_newsletters()` already calculates read percentage and sorts eligible senders by **lowest read percentage first**, breaking ties with **highest message count first**. It currently includes senders with at least four received messages. That ranking is a good starting baseline.

For example, suppose you reviewed three senders:

| Sender | Read | Messages | Your label |
| --- | ---: | ---: | --- |
| A | 10% | 20 | Consider unsubscribing |
| B | 20% | 10 | Keep |
| C | 50% | 8 | Consider unsubscribing |

The baseline ranks them A, B, C. If you only have time to review its top two suggestions, one of the two is actually labeled “consider unsubscribing.” Its **precision at 2** is therefore `1 / 2 = 50%`. A model that ranks A and C first would get `2 / 2 = 100%` on these same examples. This tiny example only explains the calculation; it is far too small to establish which method is better.

Compare both methods on the **same held-out senders**, with the **same feature snapshot** and the **same number of recommendations**. If the model does not improve on the baseline, you learned that the simpler rule may be sufficient for the available data.

## 4. Prepare the data

1. Select one mailbox and one observation period, for example the last 90 days. Choose an observation date and use only messages available by that date.
2. Verify that the mailbox has enough synced messages for that period. Check whether stored Gmail labels have been refreshed: `UNREAD` is a current state, not a history of when a message was read. Stale or incomplete data can make the read percentage misleading.
3. Use newsletter senders identified by the existing `List-Unsubscribe` logic as your starting population. Group by sender email, and use the same eligibility rule for both the baseline and model. The current analytics method also uses sender names when identifying newsletters, so inspect its output for duplicates or mismatches before creating your dataset.
4. For each eligible sender, calculate features from the observation period. The first set can be:
   - `message_count`: number of received messages.
   - `read_fraction`: number not marked `UNREAD` divided by message count; from `0` to `1`.
   - `days_since_last`: days between the latest message and the observation date.
5. Review the senders and record your own decisions independently. Do not copy the baseline's ranking into the labels; the point is to learn what you actually want. If unsure, leave the sender unlabeled for now.

Your training table should have **one row per sender**. For example, save a private local CSV with this structure (the rows below are invented):

```csv
sender,message_count,read_fraction,days_since_last,label
offers@example.com,30,0.07,2,1
python@example.com,12,0.83,5,0
travel@example.com,5,0.40,12,1
```

The `sender` column identifies rows for your review; the model below does not use it as a feature. Use real examples from your own mailbox for training. Try to label a representative mix of senders, including ones you want to keep. Fifty to a hundred labels is a possible first experiment, not a guarantee of enough data; if either class is rare, a meaningful evaluation may require substantially more.

**Privacy:** email addresses and labels are personal data. Store the CSV outside the repository or in an ignored location, and do not commit it, credentials, or raw messages. The repository's `.gitignore` does not generally ignore CSV files. For the first experiment, avoid exporting subjects or message bodies.

## 5. Split before training

Divide labeled senders into a training set and a test set, for example 80% and 20%. A sender must appear in only one set. With one row per sender this is straightforward, but check for duplicates or aliases that represent the same sender.

Train on the training set. Set aside the test set for a final comparison after you have chosen your approach. If you need to adjust features or thresholds, use a separate validation split or cross-validation **inside the training set**, then evaluate your final choice once on the test set. Repeatedly adjusting the model based on test results makes the test overly optimistic.

With very few labeled examples, results will be unstable. A stratified split attempts to preserve the proportion of both labels in each set, but requires enough examples of each class. If you cannot make a split with both classes, collect more labels rather than trusting a score.

## 6. Run a first experiment

For a local experiment, install scikit-learn in your development environment, for example with `uv add --dev scikit-learn`. This changes the project's dependency files, so do it when you are ready to implement the experiment. Pandas is already listed in `pyproject.toml`.

Save the following as a local script and replace the CSV path with your private dataset path. It expects one complete numeric row per sender with the columns in step 4, both labels represented, and enough rows for a stratified split. The three example rows above are only a format example and are not enough to train and evaluate a useful model.

```python
from pathlib import Path

import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

data = pd.read_csv(Path.home() / "newsletter-labels.csv")
features = ["message_count", "read_fraction", "days_since_last"]

assert data["sender"].is_unique, "Use one row per sender"
assert set(data["label"].unique()) == {0, 1}, "Both labels are required"
assert not data[features + ["label"]].isna().any().any(), "Fill missing values first"

train, test = train_test_split(
    data, test_size=0.2, random_state=42, stratify=data["label"]
)

# Scaling is learned from the training set only, then reused on the test set.
model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000))
model.fit(train[features], train["label"])

results = test.copy()
results["model_score"] = model.predict_proba(test[features])[:, 1]

# Evaluate at most ten suggestions; the same k is used for both rankings.
k = min(10, len(results))
baseline = results.sort_values(
    ["read_fraction", "message_count", "sender"],
    ascending=[True, False, True],
)
model_ranking = results.sort_values(
    ["model_score", "sender"], ascending=[False, True]
)
print(f"Test senders: {len(results)}; recommendations compared: {k}")
print(f"Baseline precision@{k}: {baseline.head(k)['label'].mean():.1%}")
print(f"Model precision@{k}:    {model_ranking.head(k)['label'].mean():.1%}")
```

Run the script using your project environment, for example `uv run python path/to/your_script.py`. If the stratified split fails because a class has too few examples, add more labeled senders. A fixed `random_state` makes this particular split reproducible; it does not make the result statistically reliable.

**How the code works:** `train_test_split` hides some sender rows; `StandardScaler` puts features on comparable scales; logistic regression learns from the training rows; `predict_proba` gives the model's score for label `1`. The baseline sorts the same test rows by the existing read-rate rule. Both precision values measure the fraction of top suggestions that you labeled `1`.

## 7. Interpret the result

- Compare the two precision values on the same test set. For example, `70%` versus `50%` at 10 means 7 versus 5 useful suggestions in that particular test, not a guarantee of future performance.
- Look at false positives: senders the model ranked highly that you marked “keep.” Look at false negatives: senders you wanted to consider unsubscribing from that ranked low. Ask what information the features missed.
- If the test set has fewer than 10 senders, the code uses all of them. In that case precision at `k` cannot distinguish the two rankings, because both select the whole test set. Collect more labels or choose a smaller useful `k` in advance.
- A single small test split has high uncertainty. Use cross-validation within the training data while developing, and compare both rankings across the same splits. Keep the final test set untouched until your choices are made. If your data is too small to do this meaningfully, report that limitation.
- Check that the model works for the types of senders you care about. It may only learn that low read rates usually mean unsubscribe; the baseline might already capture that.

## 8. Improve only after the first comparison

Possible next experiments are to add a frequency feature, compare a decision tree with logistic regression, or collect more labels. Change one thing at a time and compare against the same baseline. Consider class balance and precision/recall when deciding which errors matter most. A high score is not automatically a calibrated probability; calibration itself needs enough separate evaluation data.

For a more realistic future test, collect snapshots and decisions over time: train on earlier decisions and evaluate on later decisions, keeping sender overlap out of the evaluation if the goal is to rank previously unseen senders. Preserve the feature values as they existed before each decision. Current Gmail read states cannot reliably reconstruct past read states, so today's database alone may not support a valid historical backtest.

Once the result is useful, add the ranking to the existing Rich output in `src/analytics.py`. Keep the existing rule available for comparison. Add API exposure only if you need it, and keep the final unsubscribe decision with the user.

## First milestone checklist

- [ ] Choose one mailbox, a 90-day window, and an observation date.
- [ ] Check the freshness and completeness of the stored data.
- [ ] Create one feature row per eligible newsletter sender.
- [ ] Label senders yourself, including both keep and unsubscribe candidates.
- [ ] Set aside test senders; compare the read-rate baseline and logistic regression.
- [ ] Inspect incorrect suggestions and write down what you learned.
