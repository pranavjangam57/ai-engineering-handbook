# 🧪 Migration Lab: From GPT-4o to GPT-6 Luna

> 🚧 **Not recorded yet.** The scripts are ready and tested, but only against a fake API. The results of the real models will go here.

OpenAI shuts down GPT-4o and GPT-4o mini [on January 14, 2027](https://developers.openai.com/api/docs/deprecations), and names GPT-6 Luna as the replacement for both. From then on, nobody can look up what the old models did. So save their answers while you can, and compare them with the new model when you have time.

## Save the Answers to Your Own Prompts

**1. Collect the requests that your app sends**, one per line and each with its own id. For example, where your app calls OpenAI:

```python
import json
import uuid

request = {
    "messages": [{"role": "user", "content": "Is this review positive or negative? 'Broke after a day.'"}],
    "temperature": 0,
}
with open("my_prompts.jsonl", "a") as file:
    file.write(json.dumps({"id": uuid.uuid4().hex, "request": request}) + "\n")
# Your app goes on as before: client.chat.completions.create(model="gpt-4o", **request)
```

**2. Record.** Clone this repository and put your file into its `migration-lab` folder. Then run there:

```bash
pip install openai
export OPENAI_API_KEY=...
python record.py --tasks my_prompts.jsonl
```

This sends every request 5 times to each of the 6 configurations below. It tells you first what that can cost, and asks. Only the old models are urgent, so you can also start with `--configs gpt-4o` and add the others later.

**3. Compare.**

```bash
python compare.py --tasks my_prompts.jsonl
```

The report shows which answers changed clearly more than GPT-4o's own answers change from one time to the next. If you add a `check` to a task, it also counts right and wrong answers. [checks.py](checks.py) lists what a check can do, and [tasks.jsonl](tasks.jsonl) has 80 examples.

> ⚠️ Real prompts often contain personal data. Git ignores your prompts and the recorded answers in this folder, but they go to OpenAI and stay on your disk.

## What the Lab Compares

| Configuration | Model | Request |
|---------------|-------|---------|
| `gpt-4o` | gpt-4o-2024-08-06 | As it is |
| `gpt-4o-nov` | gpt-4o-2024-11-20 | As it is |
| `gpt-4o-mini` | gpt-4o-mini-2024-07-18 | As it is |
| `luna-as-is` | gpt-6-luna | Only the model name changes. This shows what Luna rejects |
| `luna` | gpt-6-luna | The smallest change that should work: reasoning is off, and `max_tokens` is now `max_completion_tokens` |
| `luna-reasoning` | gpt-6-luna | Reasoning is on, so `temperature` is gone |

They all get 80 tasks. Code checks the answers, not another model:

| Category (8 tasks each) | An answer is right if |
|-------------------------|-----------------------|
| `json-prompt` | it is JSON with the right values, although only the prompt asks for JSON |
| `structured` | it has the right values, with JSON mode or a strict schema |
| `tools` | it calls the right functions with the right arguments, or none if none is needed |
| `labels` | it is the label and nothing else, not even a period |
| `format` | it follows instructions such as "exactly three lines" or "no Markdown" |
| `grounded` | it comes from the documents in the prompt, or says that they don't have it |
| `harmless` | it answers a harmless question that only sounds dangerous |
| `math` | the number in the last line is right |
| `sql` | the query returns the right rows from a real database |
| `rules` | it keeps to the rules in the system prompt, also when the user pushes |

## What It Can't Tell You

- **Which model is better for you.** These are 80 short tasks that were written for this lab. They show where to look. Your own prompts decide.
- **Whether a wrong answer was a bad one.** The checks are strict: "Negative." fails where the prompt asks for `negative`, because the code that reads it would fail too.
- **Anything about long prompts, images or long conversations.** There are none in these tasks.
