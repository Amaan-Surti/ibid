# Ibid evaluation

Runs: Computer science: “Does retrieval-augmented generation reduce hallucinations in large language models?”; Economics / climate policy: “Does carbon pricing reduce greenhouse gas emissions?”; Psychology / neuroscience: “Does sleep deprivation impair working memory in healthy adults?”

## 1. Do the cited references exist?

Each reference is searched in OpenAlex, Crossref and Semantic Scholar. **Exact**: a work with a closely matching title exists (≥ 0.85, a dropped or added subtitle allowed). **Wrong details**: no title match, but the same first author has a similar-titled work within a year. **Not found**: nothing plausible in any index. A DOI is correct if it resolves to the cited work.

| Field | Source | Exact | Wrong details | Not found | DOIs correct |
|---|---|---|---|---|---|
| Computer science | google/gemini-3.6-flash (no retrieval) | 7/8 | 1 | 0 | 3/4 (75%) |
| Computer science | openai/gpt-5.6-luna (no retrieval) | 8/8 | 0 | 0 | 2/2 (100%) |
| Computer science | **Ibid** | 9/9 | 0 | 0 | 8/8 (100%) |
| Economics / climate policy | google/gemini-3.6-flash (no retrieval) | 7/8 | 0 | 1 | 4/8 (50%) |
| Economics / climate policy | openai/gpt-5.6-luna (no retrieval) | 7/8 | 1 | 0 | 6/8 (75%) |
| Economics / climate policy | **Ibid** | 9/9 | 0 | 0 | 9/9 (100%) |
| Psychology / neuroscience | google/gemini-3.6-flash (no retrieval) | 5/8 | 1 | 2 | 3/7 (43%) |
| Psychology / neuroscience | openai/gpt-5.6-luna (no retrieval) | 7/8 | 1 | 0 | 5/8 (62%) |
| Psychology / neuroscience | **Ibid** | 10/10 | 0 | 0 | 10/10 (100%) |
| All three | google/gemini-3.6-flash (no retrieval) | 19/24 | 2 | 3 | 10/19 (53%) |
| All three | openai/gpt-5.6-luna (no retrieval) | 22/24 | 2 | 0 | 13/18 (72%) |
| All three | **Ibid** | 28/28 | 0 | 0 | 27/27 (100%) |

## 2–3. Claim support and model comparison (writer + critic role)

Independent judge: anthropic/claude-sonnet-5.5 (different model family from every model tested). "First draft" is the writer's output before Ibid's verification and revision; "final" is what the user gets.

| Model | Field | Claims verified by Ibid (first → final) | Removed | Judge: supported, first draft | Judge: supported, final | Time | Cost |
|---|---|---|---|---|---|---|---|
| google/gemini-3.6-flash | Computer science | 15/19 → 18/19 | 1 | 16/19 | 18/19 | 147 s | $0.167 |
| google/gemini-3.5-flash-lite | Computer science | 20/20 → 20/20 | 0 | 17/20 | 17/20 | 9 s | $0.014 |
| deepseek/deepseek-v4-flash | Computer science | failed: RuntimeError: LLM call failed after 6 attempts: Empty response | | | | | |
| z-ai/glm-5.2 | Computer science | 23/26 → 27/27 | 0 | 24/26 | 26/27 | 27 s | $0.062 |
| google/gemini-3.6-flash | Economics / climate policy | 15/20 → 16/20 | 1 | 12/20 | 16/19 | 98 s | $0.151 |
| google/gemini-3.5-flash-lite | Economics / climate policy | 13/15 → 13/15 | 1 | 12/15 | 9/14 | 11 s | $0.017 |
| deepseek/deepseek-v4-flash | Economics / climate policy | failed: ValueError: Could not parse JSON from LLM response: {
  "sentences": [
    {
      "text": "The available evidence can be grouped into firm-level, sectoral, and national studies.",
      "kind": "connective",
      "citations": [],
      "evidence": [] | | | | | |
| z-ai/glm-5.2 | Economics / climate policy | 17/24 → 20/24 | 0 | 19/24 | 17/24 | 36 s | $0.098 |
| google/gemini-3.6-flash | Psychology / neuroscience | 18/23 → 22/23 | 0 | 19/23 | 20/23 | 166 s | $0.154 |
| google/gemini-3.5-flash-lite | Psychology / neuroscience | 16/16 → 16/16 | 0 | 16/16 | 16/16 | 9 s | $0.011 |
| deepseek/deepseek-v4-flash | Psychology / neuroscience | failed: ValueError: Could not parse JSON from LLM response: {
  "sentences": [
 | | | | | |
| z-ai/glm-5.2 | Psychology / neuroscience | 22/23 → 22/23 | 0 | 22/23 | 22/23 | 33 s | $0.051 |

### Averages per model

| Model | Judge-supported, first draft | Judge-supported, final | Avg cost / draft | Avg time |
|---|---|---|---|---|
| google/gemini-3.6-flash | 76% | 89% | $0.157 | 137 s |
| google/gemini-3.5-flash-lite | 88% | 83% | $0.014 | 10 s |
| deepseek/deepseek-v4-flash | – | – | – | – |
| z-ai/glm-5.2 | 89% | 88% | $0.070 | 32 s |

## Limits

- Three research questions; numbers are indicative, not statistically powered.
- The judge is a strong model, not a human expert; a human-labelled subset (eval/labels) is the next step.
- Evidence is abstracts plus open-access full text where available.
- Reference matching is automatic. On manual reading, the baseline references marked not found look like real author–year pairs given titles those authors did not use, rather than invented authors.
