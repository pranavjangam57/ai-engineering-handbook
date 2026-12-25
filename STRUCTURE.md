# 🗂️ Repository Structure

| Path | What it is |
|---|---|
| [README.md](README.md) | Start here |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to help, and the list of wanted guides |
| [docs/](docs) | The guides, one folder per topic |
| [docs/core-llm/models.json](docs/core-llm/models.json) | Model names, prices and shutdown dates. The guides are tested against it |
| [starter-kits/](starter-kits) | Apps you can run |
| [migration-lab/](migration-lab) | What changes when a model is shut down and you move to its replacement |
| [tests/](tests) | Run the code in the guides, and check prices and links |
| [assets/](assets) | Images for the guides |
| [.github/workflows/](.github/workflows) | Run all of these tests on every change, and once a week |

---

## 🧠 Structure Design Principles

### Flat over nested

Maximum **3 levels deep**. If you need a 4th level, the section needs to be split into its own top-level section.

### Starter kit isolation

Each starter kit is a **completely self-contained** directory. A developer should be able to:

```bash
cd starter-kits/rag-production
cp .env.example .env   # add your API key
docker compose up --build
```

### No orphan files

Every guide and kit is linked from the README.
