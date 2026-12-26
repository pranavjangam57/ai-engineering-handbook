<div align="center">

<img src="https://img.shields.io/github/stars/pranavjangam57/ai-engineering-handbook?style=for-the-badge&logo=github&color=FFD700" alt="Stars"/>
<img src="https://img.shields.io/github/forks/pranavjangam57/ai-engineering-handbook?style=for-the-badge&logo=github&color=4A90D9" alt="Forks"/>
<img src="https://img.shields.io/github/contributors/pranavjangam57/ai-engineering-handbook?style=for-the-badge&color=2ECC71" alt="Contributors"/>
<img src="https://img.shields.io/badge/PRs-welcome-brightgreen?style=for-the-badge" alt="PRs Welcome"/>
<img src="https://img.shields.io/github/last-commit/pranavjangam57/ai-engineering-handbook?style=for-the-badge" alt="Last commit"/>
<a href="https://github.com/pranavjangam57/ai-engineering-handbook/actions/workflows/guides.yml"><img src="https://img.shields.io/github/actions/workflow/status/pranavjangam57/ai-engineering-handbook/guides.yml?style=for-the-badge&label=code%20in%20guides" alt="Tests of the code in the guides"/></a>

<br/><br/>

# 🧠 AI Engineering Handbook

### The missing manual for building AI systems that actually work in production.

**Not theory. Not tutorials. Engineering.**

*Five guides · One starter kit · [Tests](tests) that run the code in them*

<br/>

[**🚀 Start Here**](#-start-here-pick-your-path) · [**📖 Browse Topics**](#-table-of-contents) · [**🤝 Contribute**](CONTRIBUTING.md) · [**⭐ Star this repo**](https://github.com/pranavjangam57/ai-engineering-handbook)

</div>

---

## ⚡ Why This Exists

Every AI tutorial teaches you to build a chatbot in 10 minutes.  
**Nobody teaches you what happens at minute 11** — when it hallucinates, costs $4,000/month, fails silently, and your boss is asking why.

This handbook covers the gap between **"it works on my laptop"** and **"it works at 3am under load."**

---

## 🚀 Start Here: Pick Your Path

| I want to... | Go here |
|---|---|
| Build my first production RAG system | [📂 RAG Engineering](#-rag--retrieval-systems) |
| Design a reliable AI agent | [📂 Agent Architecture](#-agent-engineering) |
| Stop my LLM from costing a fortune | [💰 Cost calculator](docs/core-llm/model-comparison.md#cost-calculator) |
| Leave GPT-4o before it shuts down on January 14, 2027 | [🧪 Migration Lab](migration-lab) |
| Evaluate my model properly | [📂 Evals & Observability](#-evals--observability) |
| Secure my AI application | [📂 AI Security](#-ai-security) |
| Clone a working production app | [📂 Starter Kits](#-starter-kits--templates) |

---

## 📖 Table of Contents

- [🧠 Core LLM Engineering](#-core-llm-engineering)
- [📂 RAG & Retrieval Systems](#-rag--retrieval-systems)
- [🤖 Agent Engineering](#-agent-engineering)
- [📊 Evals & Observability](#-evals--observability)
- [🔒 AI Security](#-ai-security)
- [🧪 Migration Lab](#-migration-lab)
- [🚀 Starter Kits & Templates](#-starter-kits--templates)
- [📚 Curated Resources](#-curated-resources)
- [🤝 Contributing](#-contributing)
- [🏆 Contributors](#-contributors)

---

## 🧠 Core LLM Engineering

> **TL;DR:** Master the primitives before you build the system.

| Guide | Description | Difficulty |
|---|---|---|
| [Model Comparison 2026](docs/core-llm/model-comparison.md) | Which tier for which task, current prices, cost calculator, self-hosting math | 🟢 Beginner |

> 📬 Missing a topic? See the [wanted guides](CONTRIBUTING.md#-wanted-guides), and write one.

---

## 📂 RAG & Retrieval Systems

> **TL;DR:** RAG is 80% retrieval engineering. Get the pipeline right — the LLM is the easy part.

### Should you use RAG?

The first line that fits decides:

```text
├── Need a certain style or format?    → NO:  Examples in the prompt, then fine-tuning
├── Real-time data required?           → NO:  Call the live API as a tool
├── Small enough to send every time?   → NO:  Put all of it in the prompt
├── Data changes frequently?           → YES: RAG is right
├── Need source citations?             → YES: RAG is right
└── Too big to send every time?        → YES: RAG is right
```

| Guide | Description | Difficulty |
|---|---|---|
| [RAG System Design](docs/rag/system-design.md) | End-to-end architecture for production RAG | 🟡 Intermediate |

### 🔥 Run a production RAG app in 10 minutes

Full working kit in [`starter-kits/rag-production/`](starter-kits/rag-production/) — FastAPI + Qdrant + BGE + Claude.

```bash
git clone https://github.com/pranavjangam57/ai-engineering-handbook.git
cd ai-engineering-handbook/starter-kits/rag-production
cp .env.example .env        # paste your ANTHROPIC_API_KEY
docker compose up --build   # starts the API on :8000 + Qdrant on :6333
```

```bash
# Ingest a document
curl -X POST http://localhost:8000/ingest \
  -H "Content-Type: application/json" \
  -d '{"text": "Customers can return any product within 30 days of delivery.", "source": "refund-policy.md"}'

# Ask a question — get a cited answer
curl -X POST http://localhost:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "How long do customers have to return a product?"}'
```

---

## 🤖 Agent Engineering

> **TL;DR:** An agent is an LLM in a loop with tools. The hard part is making the loop reliable.

```text
┌──────────────────────────────────────┐
│         PLANNING LAYER               │  ← ReAct / CoT / ToT
└──────────────┬───────────────────────┘
               ▼
┌──────────────────────────────────────┐
│          TOOL LAYER                  │  ← APIs, Code exec, Search
└──────────────┬───────────────────────┘
               ▼
┌──────────────────────────────────────┐
│         MEMORY LAYER                 │  ← Short + Long term
└──────────────┬───────────────────────┘
               ▼
┌──────────────────────────────────────┐
│         SAFETY LAYER                 │  ← Budget caps + human-in-loop
└──────────────────────────────────────┘
```

| Guide | Description | Difficulty |
|---|---|---|
| [Agent Architecture Patterns](docs/agents/architecture.md) | ReAct, Plan-and-Execute, Multi-agent, Reflexion | 🟡 Intermediate |

---

## 📊 Evals & Observability

> **TL;DR:** If you can't measure it, you can't ship it. Evals are the unit tests of AI engineering.

```text
              ┌──────────┐
              │  A/B in  │  ← Production traffic
              │   prod   │
             /└──────────┘\
            / ┌──────────┐ \
           /  │ LLM-as-  │  \  ← Automated evals
          /   │  judge   │   \
         /    └──────────┘    \
        / ┌──────────────────┐ \
       /  │  Unit evals on   │  \  ← Deterministic checks
      /   │  golden dataset  │   \
     /    └──────────────────┘    \
    └────────────────────────────────┘
```

| Guide | Description | Difficulty |
|---|---|---|
| [Eval Framework Design](docs/evals/framework-design.md) | Golden datasets, metrics, LLM-as-judge pipeline | 🟡 Intermediate |

---

## 🔒 AI Security

> **TL;DR:** AI systems have an entirely new attack surface. Most teams don't know it exists.

| Guide | Description | Difficulty |
|---|---|---|
| [Prompt Injection](docs/security/prompt-injection.md) | Four real attacks, layered defenses, and a test suite that can fail | 🟡 Intermediate |

### OWASP Top 10 for LLM Applications 2026

What this handbook covers of [the official list](https://genai.owasp.org/top-10-for-llm-applications-2026/):

| # | Risk | Where |
|---|---|---|
| 1 | Prompt Injection | [Full guide](docs/security/prompt-injection.md) |
| 3 | Excessive Agency | [Least-privilege tools](docs/security/prompt-injection.md#defense-3-least-privilege-tool-design), [human confirmation](docs/agents/architecture.md#the-safety-layer) |
| 6 | Unbounded Consumption | [Iteration limits and budget caps](docs/agents/architecture.md#the-safety-layer) |
| 10 | Improper Output Handling | [Output validation](docs/security/prompt-injection.md#defense-4-output-validation) |

---

## 🧪 Migration Lab

> **TL;DR:** Models get shut down. What breaks when you move your prompts to the replacement?

[**From GPT-4o to its replacement**](migration-lab): a script that records what GPT-4o does with your own prompts, before it shuts down on January 14, 2027, and compares the replacement with that record.

---

## 🚀 Starter Kits & Templates

> Clone → Configure → Deploy. No boilerplate. No setup hell.

| Kit | Stack | Status |
|---|---|---|
| [**Production RAG App**](starter-kits/rag-production/) | FastAPI + Qdrant + BGE + Claude | ✅ Built and tested on every change |

### What the RAG starter kit gives you

A fully working REST API that you can point at your own documents:

```text
starter-kits/rag-production/
├── main.py              ← FastAPI: /ingest, /ingest/batch, /query, /health
├── src/rag.py           ← Pipeline: embed → retrieve → rerank → generate
├── src/chunker.py       ← Token-based + markdown-aware chunking
├── src/models.py        ← Typed Pydantic request/response schemas
├── evaluate.py          ← Does the search find the right text in your documents?
├── docker-compose.yml   ← One command: API + Qdrant vector DB
├── Dockerfile
├── requirements.txt     ← Exact versions
├── .env.example         ← Copy to .env, add your API key, done
└── tests/               ← Unit tests, and one that runs the whole stack
```

**Real use cases you can build on top of this today:**
- Internal knowledge base Q&A
- Document search with citations
- Customer support bot grounded in your docs
- Research assistant over papers, once you extract their text

---

## 📚 Curated Resources

<details>
<summary>📰 Must-Read Papers</summary>

| Paper | Year | Why It Matters |
|---|---|---|
| [Attention Is All You Need](https://arxiv.org/abs/1706.03762) | 2017 | The transformer architecture that started everything |
| [RAG: Retrieval-Augmented Generation](https://arxiv.org/abs/2005.11401) | 2020 | Foundational RAG paper |
| [ReAct: Reasoning and Acting](https://arxiv.org/abs/2210.03629) | 2022 | The basis of most agent frameworks today |
| [Constitutional AI](https://arxiv.org/abs/2212.08073) | 2022 | How to align models at scale |
| [LLM-as-a-Judge](https://arxiv.org/abs/2306.05685) | 2023 | Using LLMs to evaluate LLMs |
| [Self-RAG](https://arxiv.org/abs/2310.11511) | 2023 | Adaptive retrieval augmentation |

</details>

<details>
<summary>🎥 Best Video Courses</summary>

| Course | Provider | Level | Cost |
|---|---|---|---|
| [Deep Learning Specialization](https://www.deeplearning.ai/courses/deep-learning-specialization/) | DeepLearning.AI | Beginner | Paid |
| [LLMOps](https://learn.deeplearning.ai/llmops) | DeepLearning.AI | Intermediate | Free |
| [Building with Anthropic](https://www.anthropic.com/learn) | Anthropic | Intermediate | Free |
| [Full Stack LLM Bootcamp](https://fullstackdeeplearning.com/llm-bootcamp/) | FSDL | Advanced | Free |

</details>

<details>
<summary>🛠️ Essential Tools & Frameworks</summary>

| Tool | Category | Use Case |
|---|---|---|
| [LangChain](https://python.langchain.com) | Orchestration | Chains, agents, RAG pipelines |
| [LlamaIndex](https://www.llamaindex.ai) | RAG | Data indexing and retrieval |
| [Langfuse](https://langfuse.com) | Observability | Tracing, evals, prompt management |
| [RAGAS](https://ragas.io) | Evaluation | RAG-specific evaluation metrics |
| [Qdrant](https://qdrant.tech) | Vector DB | High-performance vector search |
| [vLLM](https://github.com/vllm-project/vllm) | Inference | High-throughput LLM serving |
| [Instructor](https://github.com/jxnl/instructor) | Structured Output | Type-safe LLM outputs |
| [DSPy](https://dspy.ai) | Optimization | Programmatic prompt optimization |

</details>

---

## 🤝 Contributing

This handbook grows through community contributions. Every guide written, every bug fixed, every resource added helps the next engineer.

**Read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a PR.**

| How to contribute | What it takes |
|---|---|
| ✍️ [Write a wanted guide](CONTRIBUTING.md#-wanted-guides) | 2–4 hours |
| 🐛 [Fix incorrect content](https://github.com/pranavjangam57/ai-engineering-handbook/issues/new?template=bug_report.md) | 15 minutes |
| 🔗 [Add a curated resource](https://github.com/pranavjangam57/ai-engineering-handbook/issues/new?template=add_resource.md) | 5 minutes |
| 💬 [Start a discussion](https://github.com/pranavjangam57/ai-engineering-handbook/discussions) | 2 minutes |

---

## 🏆 Contributors

<a href="https://github.com/pranavjangam57/ai-engineering-handbook/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=pranavjangam57/ai-engineering-handbook" alt="Contributors"/>
</a>

*Every contributor is listed here automatically.*

---

## 📜 License

MIT — see [LICENSE](LICENSE). Share freely. Credit kindly. Build boldly.

---

<div align="center">

**If this saved you time, saved you money, or saved you from a 3am incident — ⭐ star this repo.**

*It takes 2 seconds and helps other engineers find it.*

[⭐ Star on GitHub](https://github.com/pranavjangam57/ai-engineering-handbook)

</div>
