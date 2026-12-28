# LLM Model Comparison 2026

> **TL;DR:** There is no single best model. There is only the best model for your specific task, latency budget, and cost target. This guide gives you the decision framework.

---

## Table of Contents

- [The Model Landscape](#the-model-landscape)
- [Decision Framework](#decision-framework)
- [Head-to-Head Comparison](#head-to-head-comparison)
- [Task-Based Routing Guide](#task-based-routing-guide)
- [Cost Calculator](#cost-calculator)
- [Self-Hosted vs API](#self-hosted-vs-api)
- [Further Reading](#further-reading)

---

## The Model Landscape

Every provider sells three tiers. Pick your tier before picking a model.

```text
TIER 1 — FRONTIER (Best quality, highest cost)
  Use when: reasoning, complex code, research, multi-step analysis

TIER 2 — BALANCED
  Use when: most production tasks

TIER 3 — FAST/CHEAP
  Use when: classification, routing, simple extraction, high-volume tasks
```

Models change every few months and tiers don't. So this guide gives advice by tier, and names models only in [one table](#head-to-head-comparison).

> 💡 **The most impactful cost optimization:** Route simple tasks to Tier 3. At the prices below, moving 70% of your requests from Claude Opus 5.6 to Claude Haiku 5.5 cuts the bill by 68%.

---

## Decision Framework

Run through this before choosing a model:

```text
What does this task require?
│
├── Complex reasoning / multi-step analysis?
│   └── Tier 1
│
├── Code generation or debugging?
│   ├── Simple functions → Tier 2
│   └── Complex systems → Tier 1
│
├── RAG / document Q&A?
│   └── Tier 2 — retrieval does the heavy lifting
│
├── Classification / routing / extraction?
│   └── Tier 3 — overkill to use Tier 1 here
│
├── Long document summarization (>100k tokens)?
│   └── Tier 2 — but check the price for long prompts: some models charge more
│
├── Image / multimodal tasks?
│   ├── Complex image analysis → Tier 1
│   └── Simple OCR / captioning → Tier 3
│
└── Real-time / sub-second latency required?
    └── Tier 3 or self-hosted OSS model
```

---

## Head-to-Head Comparison

### Proprietary Models

Prices are per 1M tokens, checked on December 25, 2026. All of these read prompts of up to about 1M tokens.

| Tier | Model | API name | Input | Output | Longer prompts |
|---|---|---|---|---|---|
| 1 | Claude Opus 5.6 | `claude-opus-5-6` | $4.00 | $20.00 | Same price |
| 1 | GPT-6.3 Astra | `gpt-6.3-astra` | $8.00 | $40.00 | Over 272K tokens: $16 / $60 |
| 1 | Gemini 4 Carbon | `gemini-4-carbon` | $4.00 | $20.00 | Same price |
| 2 | Claude Sonnet 5.6 | `claude-sonnet-5-6` | $2.00 | $10.00 | Same price |
| 2 | GPT-6.2 Sol | `gpt-6.2-sol` | $2.00 | $10.00 | Over 272K tokens: $4 / $15 |
| 2 | Gemini 3.8 Flash | `gemini-3.8-flash` | $1.50 | $7.50 | Same price. Half price until December 31, 2026 |
| 3 | Claude Haiku 5.5 | `claude-haiku-5-5` | $0.10 | $0.50 | Over 100K tokens: $0.50 / $2.50 |
| 3 | GPT-6 Luna | `gpt-6-luna` | $0.10 | $0.50 | Over 272K tokens: $0.20 / $0.75 |
| 3 | Gemini 3.5 Flash-Lite | `gemini-3.5-flash-lite` | $0.30 | $2.50 | Same price |

Official pages: [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) · [OpenAI](https://developers.openai.com/api/docs/pricing) · [Google](https://ai.google.dev/gemini-api/docs/pricing). The same data as a file: [models.json](models.json).

> ⚠️ **GPT-4o and GPT-4o mini shut down on January 14, 2027.** After that, API calls to them fail. [OpenAI's replacement](https://developers.openai.com/api/docs/deprecations) for both is GPT-6 Luna, which is not a drop-in change. Save GPT-4o's answers to your own prompts while you still can: [here is a script for it](../../migration-lab).

This table doesn't rank quality, because a ranking on someone else's tasks says little about yours. Shortlist with the leaderboards under [Further Reading](#further-reading), then [run your own evals](../evals/framework-design.md).

### Open-Source Models (Self-Hosted)

New open models appear every month, so check these three things on the model card:

1. **GPU memory.** Parameters × bytes per parameter, plus about 20% for the cache and runtime:

   | Parameters | 16-bit (2 bytes) | 8-bit (1 byte) | 4-bit (0.5 bytes) |
   |---|---|---|---|
   | 8B | 19 GB | 10 GB | 5 GB |
   | 30B | 72 GB | 36 GB | 18 GB |
   | 70B | 168 GB | 84 GB | 42 GB |
   | 400B | 960 GB | 480 GB | 240 GB |

   Mixture-of-experts models run only some of their parameters at a time, which makes them faster. They still need memory for all of them. Long prompts and many users at once need more than 20%.
2. **License.** Apache 2.0 and MIT allow commercial use. Some model licenses limit it by company size, or forbid selling the model as a service.
3. **Quality after compression.** Benchmarks usually describe the 16-bit version. Run your evals on the version you will deploy.

---

## Task-Based Routing Guide

Map your tasks to the right model tier:

| Task | Tier | Why |
|---|---|---|
| Customer support classification | 3 | Simple intent detection — Tier 1 is overkill |
| RAG answer generation | 2 | Retrieval quality > model quality here |
| Complex code review | 1 | Needs deep reasoning about code architecture |
| SQL generation (simple) | 3 | Well-structured, predictable output |
| SQL generation (complex joins) | 1 | Requires schema reasoning |
| Document summarization | 2 | Move to Tier 3 if your evals allow it |
| Legal/contract analysis | 1 | High stakes — worth the cost |
| Sentiment analysis | 3 | Three-class classification — use cheapest |
| Creative writing | 1 | Nuance and tone matter |
| Data extraction (structured) | 3 | Fast and cheap with [structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs) |
| Multi-step research | 1 | Complex reasoning across many steps |
| Translation | 2 | Test each language pair: quality differs a lot between them |
| Embeddings | — | Use a dedicated embedding model — not a chat model |

These are starting points. Start one tier up, build evals, then move down as far as they allow.

---

## Cost Calculator

Use this to estimate monthly LLM costs before committing to a model:

```python
def estimate_monthly_cost(
    requests_per_day: int,
    avg_input_tokens: int,
    avg_output_tokens: int,
    model: str
) -> dict:
    """Estimated monthly LLM cost, at the prices of December 25, 2026."""
    PRICING = {
        # USD per 1M input tokens, per 1M output tokens, and the longest prompt at this price
        "claude-opus-5-6":       (4.00, 20.00, 1_000_000),
        "gpt-6.3-astra":         (8.00, 40.00, 272_000),
        "gemini-4-carbon":       (4.00, 20.00, 1_000_000),
        "claude-sonnet-5-6":     (2.00, 10.00, 1_000_000),
        "gpt-6.2-sol":           (2.00, 10.00, 272_000),
        "gemini-3.8-flash":      (1.50, 7.50,  1_000_000),
        "claude-haiku-5-5":      (0.10, 0.50,  100_000),
        "gpt-6-luna":            (0.10, 0.50,  272_000),
        "gemini-3.5-flash-lite": (0.30, 2.50,  1_000_000),
    }
    
    if model not in PRICING:
        raise ValueError(f"Unknown model: {model}")
    
    input_price, output_price, max_prompt = PRICING[model]
    if avg_input_tokens > max_prompt:
        raise ValueError(f"{model} costs more for prompts over {max_prompt:,} tokens")
    monthly_requests = requests_per_day * 30
    
    monthly_input_cost = (monthly_requests * avg_input_tokens / 1_000_000) * input_price
    monthly_output_cost = (monthly_requests * avg_output_tokens / 1_000_000) * output_price
    total = monthly_input_cost + monthly_output_cost
    
    return {
        "model": model,
        "monthly_requests": f"{monthly_requests:,}",
        "monthly_input_cost": f"${monthly_input_cost:,.2f}",
        "monthly_output_cost": f"${monthly_output_cost:,.2f}",
        "total_monthly_cost": f"${total:,.2f}",
        "cost_per_request": f"${(total / monthly_requests):.5f}"
    }

# Example: 10,000 requests/day, 500 input tokens, 300 output tokens
for model in ["claude-opus-5-6", "claude-sonnet-5-6", "gemini-3.5-flash-lite", "claude-haiku-5-5"]:
    result = estimate_monthly_cost(10_000, 500, 300, model)
    print(f"{result['model']}: {result['total_monthly_cost']}/month")

# Output:
# claude-opus-5-6: $2,400.00/month
# claude-sonnet-5-6: $1,200.00/month
# gemini-3.5-flash-lite: $270.00/month
# claude-haiku-5-5: $60.00/month
```

> ⚠️ **This is why model routing matters.** The same workload costs $2,400/month on Opus and $60/month on Haiku. If Haiku handles 70% of your tasks acceptably, route them there.

> ⚠️ **Count the thinking tokens.** Most current models think before they answer, and you pay for that as output even though you don't see it. Take `avg_output_tokens` from the `usage` field of real responses, not from the length of the answers.

---

## Self-Hosted vs API

| Factor | API (Managed) | Self-Hosted OSS |
|---|---|---|
| **Setup time** | Minutes | Days to weeks |
| **Operational burden** | Zero | High (GPU infra, updates, scaling) |
| **Data privacy** | Data leaves your infra | Full data control |
| **Cost at scale** | Linear with usage | Fixed infra cost, near-zero per-token |
| **Model quality** | Best available | Slightly behind frontier |
| **Latency** | Variable (network) | Predictable (local) |

### Break-even calculation

```python
def self_hosting_cost(gpu_hourly: float, gpus: int, engineer_hours: float, engineer_hourly: float) -> float:
    """Monthly cost of GPUs that run all day, plus the people who keep them running."""
    return gpu_hourly * gpus * 24 * 30 + engineer_hours * engineer_hourly

# Example numbers, not quotes: 2 GPUs (one can fail), 20 hours of work a month
print(f"${self_hosting_cost(gpu_hourly=2.50, gpus=2, engineer_hours=20, engineer_hourly=100):,.0f}/month")
# Output:
# $5,600/month
```

Compare that with the API bill for the **same quality**: an open model that you run on two GPUs competes with Tier 3, not with Tier 1. At $0.10 / $0.50 per 1M tokens, $5,600 pays for 28 million requests of the size above, or 11 every second, day and night. Below that volume, an API is cheaper.

> 💡 At today's Tier 3 prices, cost is rarely the reason to self-host. Better reasons: data that can't leave your servers, a model you fine-tuned yourself, or a version that nobody can shut down.

---

## Further Reading

- [LMArena Leaderboard](https://lmarena.ai/leaderboard) — Human-rated model comparisons, updated continuously
- [Artificial Analysis](https://artificialanalysis.ai) — Independent benchmarks for quality, speed, and cost
- [Anthropic Model Documentation](https://platform.claude.com/docs/en/about-claude/models/overview) — Official Claude model specs and pricing
- [Together AI Pricing](https://www.together.ai/pricing) — Affordable OSS model hosting for self-hosting evaluation
