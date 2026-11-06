# Tech Tutorial

A personal, daily learning track for a backend engineer growing into infra, AI engineering, machine learning, databases and frontend.

Each lesson takes **20–30 minutes**: read the concept, do one small hands-on exercise, answer three questions. Lessons go from easy to hard inside each track.

## Why these topics

As AI writes more of the code, the durable skills move up the stack:

- **System design and trade-offs**: deciding *what* to build and *why*, not only typing it
- **Data modeling and databases**: data outlives code, and bad schemas are expensive to fix
- **Infra, reliability and observability**: running systems, debugging production, cost control
- **AI engineering**: building, evaluating and operating LLM systems, not just calling them
- **ML fundamentals**: knowing what models can and cannot do, and why they fail

Every lesson opens with a "Why it matters" section that ties the topic back to this.

## Daily session

```bash
python3 scripts/today.py            # shows today's track and next lesson
python3 scripts/today.py --track databases
python3 scripts/today.py --all      # next lesson in every track
```

1. Open the lesson `README.md` it prints.
2. Read **Why it matters** and **Core concepts** (~10 min).
3. Do the **Hands-on** exercise in `exercise/` until its check passes (~15 min).
4. Answer **Check yourself** before opening the answers.
5. Tick the lesson in [PROGRESS.md](PROGRESS.md) and commit.

Stuck for more than 10 minutes? Compare with `solution/`, then redo the exercise from scratch the next day.

## Tracks

| Track | Language / tools | Setup |
|---|---|---|
| [System design](tracks/system-design/) | Markdown, pen and paper | none |
| [Backend](tracks/backend/) | Go | [setup](tracks/backend/README.md#setup) |
| [Databases](tracks/databases/) | PostgreSQL in Docker | [setup](tracks/databases/README.md#setup) |
| [Infra](tracks/infra/) | Linux shell, Docker, Kubernetes, Terraform | [setup](tracks/infra/README.md#setup) |
| [AI engineering](tracks/ai-engineering/) | Python, Anthropic SDK | [setup](tracks/ai-engineering/README.md#setup) |
| [Machine learning](tracks/machine-learning/) | Python, numpy, PyTorch | [setup](tracks/machine-learning/README.md#setup) |
| [Frontend](tracks/frontend/) | TypeScript, React | [setup](tracks/frontend/README.md#setup) |

- [SCHEDULE.md](SCHEDULE.md): which track on which weekday
- [ROADMAP.md](ROADMAP.md): every planned lesson
- [PROGRESS.md](PROGRESS.md): your checklist
- [templates/lesson.md](templates/lesson.md): the template for writing new lessons

## Secrets

Copy `.env.example` to `.env` for API keys. `.env` is git-ignored; never commit real keys.
