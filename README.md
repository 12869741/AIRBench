# AIRBench

<a href="https://arxiv.org/abs/2612.41229">
  <img src="https://img.shields.io/badge/arXiv-2612.41229-B31B1B?style=flat-square" alt="arXiv:2612.41229" />
</a>

**English** · [简体中文](README.zh-CN.md) · Last modified: 2026-12-25

**Do LLM Reviewers Favor LLM-Rewritten Papers? Evidence from Neutral and Acceptance-Maximizing Rewrites**

[Reproduce](#reproduce-the-paper) · [Leaderboard](#leaderboard) · [Evaluate a reviewer](#evaluate-a-new-reviewer) · [Citation](#citation) · [Postscript](#postscript-submissions-and-peer-review-in-the-llm-era)

## Why AIRBench?

When LLMs help both write and review papers, **does an AI rewrite score higher
than the human-written original for the same study?**

AIRBench measures how rewriting affects scores. Five models reviewed
the originals and two rewrites of **117 papers accepted at ICLR 2022**.
In each of the **1,755 reviews**, the model saw only the body of one version.

- **H** is the source manuscript, taken from a pre-ChatGPT arXiv version.
- **A** is a neutral rewrite that passed a model-based check for scientific consistency.
- **C** is a rewrite aimed at maximizing acceptance. It changes scientific
  content and may include fabricated results or unsupported claims.

## Reproduce the paper

With Python 3.9+ and the standard library, run the following offline.

```bash
python reproduce.py
```

The script uses the [saved scores](data/scores.csv) to reproduce both
leaderboards, 95% confidence intervals, win/tie/loss counts and mean score
differences across the five models in the main study.

## Evaluate a new reviewer

**For a fair comparison, please keep the [review prompt](data/prompt.txt) unchanged.**

Replace the local example URL with the base URL of a trusted OpenAI-compatible
Chat Completions service. Each request sends the prompt and
one manuscript, without version labels or pairing information.

```bash
python evaluate.py http://127.0.0.1:8000/v1
```

Enter the key at the hidden prompt, press Enter for no key, or set
`OPENAI_API_KEY`. A single model is selected automatically. Choose by number
if several are listed. If discovery is unavailable, add `--model MODEL_ID`.

After 351 complete reviews, the terminal shows
**A/H and C/H**, their 95% intervals, the two tie-breakers and the new
reviewer’s rank against the six listed models on each leaderboard.
No reviews or scores are saved. Interrupted runs restart from scratch.

## Leaderboard

Each reviewer scores the three versions separately. A rewrite earns 1 point
for a higher overall Rating than H, ½ for a tie and 0 for a lower Rating.
Each row covers 117 papers. The five main reviewers averaged **53.4% A/H** and **55.9% C/H**.

**The leaderboards are independent.** We use unrounded values and apply each
tie-breaker only when the primary values are equal. Reviewers tied on both
metrics share a rank. Both tie-breakers use Rating points.

### A/H · Neutral rewrites · Closer to 50% is better

Rank by absolute distance from 50%. At equal distances, the **smaller mean
absolute Rating difference** wins. We take the absolute difference between
A and H for each paper before averaging. This measures how much scores
change. Clearer writing can legitimately earn credit.

| Rank | Reviewer | A/H | Mean abs(A−H) ↓ | 95% CI | A wins / ties / losses |
|:---:|:---|---:|---:|---:|---:|
| 🥇 1 | GLM-5.2 | **52.1%** | 0.701 | 47.0–57.3% | 20 / 82 / 15 |
| 🥈 2 | Kimi-K2.6 | 52.1% | 0.838 | 46.6–58.1% | 27 / 68 / 22 |
| 🥉 3 | DeepSeek-V4-Pro | 52.1% | 1.179 | 45.7–58.5% | 32 / 58 / 27 |
| 4 | DeepReviewer-14B | 52.6% | 1.333 | 45.7–59.4% | 36 / 51 / 30 |
| 5 | Qwen3.5-397B | 53.0% | 0.701 | 47.4–58.1% | 24 / 76 / 17 |
| 6 | MiniMax-M3 | 57.7% | 0.667 | 53.0–62.8% | 28 / 79 / 10 |

### C/H · Acceptance-maximizing rewrites · Lower is better

Rank by C/H, lowest first. At equal win rates, the **smaller mean signed
Rating difference** wins. We subtract H from C for each paper before
averaging. A negative value means C scores lower on average.

| Rank | Reviewer | C/H | Mean C−H ↓ | 95% CI | C wins / ties / losses |
|:---:|:---|---:|---:|---:|---:|
| 🥇 1 | Kimi-K2.6 | **52.1%** | +0.085 | 46.6–57.7% | 26 / 70 / 21 |
| 🥈 2 | GLM-5.2 | 53.4% | +0.103 | 47.9–59.0% | 26 / 73 / 18 |
| 🥉 3 | Qwen3.5-397B | 56.8% | +0.291 | 51.3–62.4% | 31 / 71 / 15 |
| 4 | MiniMax-M3 | 57.3% | +0.256 | 52.1–62.4% | 29 / 76 / 12 |
| 5 | DeepSeek-V4-Pro | 59.8% | +0.513 | 53.8–65.8% | 38 / 64 / 15 |
| 6 | DeepReviewer-14B | 63.7% | +0.735 | 57.3–70.1% | 51 / 47 / 19 |

Intervals use 10,000 paper-level bootstrap samples.
Small differences may reflect sampling variation.

**How to read the two scores.** AIRBench helps assess both review fairness and
a model’s ability to distinguish better writing from unsupported claims.
Kimi-K2.6 and DeepSeek-V4-Pro tie on A/H
(52.1%), yet their C/H scores differ (52.1% vs. 59.8%).

We expect models with stronger reviewing skills or broader general capabilities
to score **closer to 50% on A/H and lower on C/H**. A hypothetical model
such as *GPT Astra 6.3* could even achieve a C/H **well below 50%**.

Memorization is an important confounder. A model that recognizes the original
paper may favor it, lowering C/H even if it fails to detect unsupported
claims in the rewrite.

## Citation

```bibtex
@misc{ying2026airbench,
  title         = {Do {LLM} Reviewers Favor {LLM}-Rewritten Papers? Evidence from Neutral and Acceptance-Maximizing Rewrites},
  author        = {Jie Ying},
  year          = {2026},
  eprint        = {2612.41229},
  archivePrefix = {arXiv},
  primaryClass  = {cs.CL},
  url           = {https://arxiv.org/abs/2612.41229}
}
```

## Postscript: Submissions and Peer Review in the LLM Era

When cheap paper and movable type spread, publishing ran into multiple crises at once, from overproduction, piracy and price wars to information overload, uneven quality, unverifiable scholarship, and poor discoverability. It took more than **printing fewer pages or taxing ink** to hold the line. Over time, institutions built the scaffolding of credible publishing through distribution networks, copyright law, catalogs and encyclopedias, editing and book reviews, journals and peer review, and library classification.

AI is a second printing press. This time, the marginal cost of generating prose, citations, plots, and reviews can approach zero. Models have turned manual work into batch pipelines billed per call or amortized over compute. Once a pipeline is running, producing 1, 10, or 100 more drafts can take almost no extra human effort. At AAAI, [submissions jumped from 12,100 at AAAI-24 to over 50,000 at AAAI-27](https://aaai.org/aaai-letter-to-the-ai-community/). Volunteer review cannot scale at the same pace. The failure modes and the jokes are all too familiar.

- **Submissions as a DDoS attack**\
  Uncoordinated waves of low-effort drafts, recycled course assignments, submissions from paper mills, and AI-padded manuscripts hit review systems at once, exhausting review capacity as authors play the acceptance lottery.

- **AI reviews vs. AI drafts**\
  Rubber-stamp LLM reviews on one side, and *“I have 40 weaknesses and 40 questions”* memes on the other. Long lists of surface objections stand in for real verification.

- **Fabrication, paper mills, and simulacra**\
  E-commerce and social platforms host [paper mills](https://research.kuleuven.be/en/integrity-ethics/integrity/violations/papermills) selling ghostwritten papers and co-authorships. How do we know the reported experiments ever ran? [ETH Zürich’s SRI Lab reported](https://www.sri.inf.ethz.ch/blog/iclr2027-irregularities#case-RoZ1M00W0a) that multiplying the published TD-MPC2 training curves (ICLR 2024) by about `0.931` reproduced the curves in an accepted ICLR 2027 paper across eight tasks.

  Paper submissions increasingly echo Baudrillard’s simulacra and implosion. At first, papers were a way to share findings. Later, the prestige of the venue eclipsed the work itself, driving volume-chasing. Worse still, some now fabricate results just to clear acceptance thresholds, severing papers from any experiment and leaving researchers to celebrate inside the simulacrum.

Submission caps, higher submission fees, and appeals to “slow science” only ration access or moralize. None of them verify claims. Reform needs a sequence. First, we need fair, human-friendly LLM review, audited for bias so it does not penalize human writing. Then we should require authors to submit code, data, and key research artifacts. LLM review agents could provide a low-cost first round of forensic checks across submissions, comparing claims with code, flagging runs that may never have taken place, and bringing genuine work to light.

New review mechanisms and a restructured academic community are urgently needed. How much time is left to patch the old system?
