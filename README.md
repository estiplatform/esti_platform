# Esti

Turns a construction tender package into a checked bill of quantities, an estimate and a quote.

## Start

Needs Node 22 or newer and Python 3.11 or newer.

```
npm install     once: installs the frontend and the backend
npm start       builds the site and runs it at http://127.0.0.1:8020
npm run dev     for changing the code: http://127.0.0.1:5173, reloads as you edit
npm test        backend tests
```

In VS Code, open the terminal (Ctrl+`) and type `npm start`, or press Ctrl+Shift+B.

Ctrl+C stops everything. Only this computer can open the site.

- **Frontend:** `frontend/`, React and Tailwind
- **Backend:** `backend/`, a Python API (FastAPI). Python because the PDF, OCR and Excel libraries it relies on are there.
- **Database:** SQLite, in `data/esti.db`. It is created by itself, with no server to install.
- **API key (optional):** `.env`, or the Settings page

## The AI

Esti uses `qwen3.5:4b` on this computer, through Ollama in `.tools`. Nothing leaves the computer and there is no limit. A second small model, `bge-small-en-v1.5`, compares meanings to suggest rates.

OpenRouter's free online models are optional. They are off until you add a key and choose them on the Settings page.

## Why the numbers can be trusted

The AI never supplies a quantity. Code splits each sheet into numbered notes, schedule rows, dimensions and counted labels. The AI says which of those apply and gives a formula. Then `backend/app/verify.py`:

1. rejects items whose note does not exist or says something else
2. checks every number is printed where the AI says it is, in that unit
3. counts labels itself
4. does the arithmetic with units, so length times height must give an area
5. leaves the quantity open, and raises a query, if anything fails

Quantities the drawings state outright ("allow for 7.5m for bidding purposes") are read by code, whether or not the AI notices them. Unit rates only ever come from your own past estimates.

## Lines without a quantity

Labels, limits, detail headings and repeats are not work to price. `backend/app/tidy.py` sets them aside with the reason, under "Set aside" on the Quantities step, and any of them can be brought back. Where the drawing prints one spacing, enter the length and Esti works out the count.

## Training the local model

`training/` teaches the model this job on this computer. `make_data.py` writes practice drawings whose answers are known, `train.py` trains a small add-on, `export.py` turns it into a file for Ollama and `check.py` scores the result. Use a trained model only if it beats the original on real sheets.

## Layout

- `backend/app/extract.py` reads PDFs and scans
- `backend/app/measure.py` units and arithmetic
- `backend/app/verify.py` the checks
- `backend/app/revisions.py` which copy of a sheet counts, `schedules.py` quantities from footing schedules, `embed.py` rate suggestions
- `backend/app/pipeline.py` jobs, `ai.py` models, `prompts.py` instructions
- `backend/app/rates.py`, `estimate.py` price list and exports
- `frontend/src` React and Tailwind interface
- `data/` your projects, database and downloads. Back this folder up. It also holds any API keys saved on the Settings page.
- `scripts/` what the npm commands run
