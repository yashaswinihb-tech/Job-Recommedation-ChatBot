# JobMatch AI — Job Recommendation Chatbot

A zero-dependency Python 3.12 conversational job recommendation chatbot featuring a hybrid **TF-IDF + multi-criteria scoring engine**, natural-language profile extraction, resume text analysis, SQLite session persistence, a web chat UI, and an interactive CLI.

## Features

- **Conversational Profile Extraction**: Understands skills & aliases (`py`, `ts`, `k8s`, `reactjs`, `postgres`, `llm`, etc.), skill exclusions (`without Docker`, `remove Java`), years of experience, seniority (`Entry`, `Mid`, `Senior`, `Lead`), work mode (`Remote`, `Hybrid`, `Onsite`), location, and minimum salary (`$140k+`).
- **Multi-Turn Refinement**: Incrementally refines recommendations across conversation turns (e.g., *"I know Python and SQL"* -> *"Make it remote only above $130k"* -> *"What skills am I missing for #1?"*).
- **Hybrid Recommendation Engine**: Ranks roles using weighted skill overlap, TF-IDF cosine similarity, domain alignment, experience fit, work mode/location, and salary fit — with transparent match reasons and skill-gap analysis.
- **Resume Analyzer & Live Profile Sidebar**: Paste a resume or bio to populate your profile, or edit skills/filters directly in the sidebar.
- **Bookmarks & Job Catalog**: Save interesting roles and browse/filter all 28 curated positions.

## Project Structure

- `app.py` — Threaded HTTP server serving the web UI and JSON API endpoints
- `cli.py` — Terminal chat interface
- `chatbot/models.py` — Data models (`JobListing`, `UserProfile`, `JobMatch`, `ChatResponse`)
- `chatbot/nlp.py` — NLP entity, skill, salary, experience, and intent extraction
- `chatbot/recommender.py` — Pure-Python TF-IDF + multi-factor job ranking engine
- `chatbot/engine.py` — Stateful conversation manager with SQLite persistence
- `data/jobs.json` — Curated catalog of 28 tech, data, design, product, and security roles
- `static/` — Web chat UI (`index.html`, `styles.css`, `app.js`)
- `tests/test_chatbot.py` — Unit and HTTP integration tests

## Quick Start

No external dependencies are required (Python 3.10+ standard library only).

### Run the Web App

```bash
python app.py
```

Then open `http://127.0.0.1:8000` in your browser. (Use `--port 8080` to change the port.)

### Run the CLI Chatbot

```bash
python cli.py
```

### Run Tests

```bash
python -m unittest discover -s tests -v
```
