# Fast-tier model shoot-out

Reference for agreement: anthropic/claude-sonnet-5.5 (screening decisions at relevance ≥ 0.3, and outcome direction). Quote verification is checked by code: the quote must appear verbatim in the abstract.

| Model | Screening agreement | Relevant papers kept | Quotes verified | Direction agreement | Failures | Cost (40 screened + 24 extracted) | Time |
|---|---|---|---|---|---|---|---|
| google/gemini-3.5-flash-lite | 89% | 100% | 100% | 67% | 0 | $0.0256 | 10 s |
| anthropic/claude-haiku-5.5 | 89% | 100% | 96% | 67% | 0 | $0.0136 | 16 s |
| deepseek/deepseek-v4.1-flash | 92% | 100% | 100% | 75% | 0 | $0.0208 | 56 s |
| z-ai/glm-5.3-flash | 89% | 100% | 100% | 75% | 0 | $0.0180 | 89 s |

Reference run cost $0.2102.
Small sample (40 screening decisions, 24 extractions): use it to rule models out, not to rank close ones.