# Esti

Esti turns a construction tender package into a priced BOQ. You add the drawings (PDF), specifications, price form and any takeoff you already have. Esti lists the work, measures it, prices every line for Canada and North America, and gives you Excel and Word files.

It runs on your own computer. Your tender files stay in the `data` folder. Only the parts the AI needs to read are sent to OpenAI.

## Start it

You need [Node.js](https://nodejs.org) 20.19 or newer (the LTS version is fine) and an OpenAI API key from [platform.openai.com](https://platform.openai.com). OpenAI bills API use to that account. A ChatGPT subscription is separate.

In a terminal:

```
git clone https://github.com/estiplatform/esti_platform.git
cd esti_platform
npm install
npm start
```

Open http://localhost:4310, go to **Settings**, paste your OpenAI API key. Then open **Tenders**, add a tender, drop in the files and press **Build my estimate**.

## How the estimate is made

| Step | Who does it |
|---|---|
| Sort files, find revisions, import your takeoff, price list and price form | Code |
| Read dates, bid rules, scope, allowances and risks | AI |
| List all the work, including what your takeoff leaves out | AI |
| Mark new work on each drawing sheet | AI |
| Turn marks into lengths and areas from the printed scale | Code |
| Fill quantities that can't be measured, with a reason | AI |
| Match your own rates | Code |
| Labour hours, material and equipment for everything else | AI |
| Look up supplier prices for the most expensive materials | AI with web search |
| Totals, markups, tax, Excel and Word files | Code |
| Check for missing work, double counting and odd prices | AI |

Every price is labelled: **Priced** (your rate, a quote, a supplier or published price), **AI estimate** (built from labour hours, material and equipment) or **Allowance**. AI estimates are a starting point. Confirm the large ones before you bid.

## Your data

- Everything is saved in `data`. Copy that folder to back up Esti.
- `data` and `.env` are never committed to Git, because they hold your tenders and your API key.
- Esti only answers on your own computer. It has no login, so do not put it on a public server as it is.

## For developers

```
npm run dev     # server on 4310, React with live reload on 5173
npm test        # engine and server tests
npm run build   # production build in dist
```

- `src/pages`, `src/components`: the React interface
- `src/engine`: takeoff, pricing, prompts, Excel and Word files
- `src/platform`: the same app runs on the local server or as a Claude artifact
- `server`: Express server, file storage and the connection to OpenAI

You can also keep the key in a file called `.env` in the main folder, as `OPENAI_API_KEY=sk-...`. It is used instead of the key saved in Settings. To use other models, add `ESTI_OPENAI_MODEL`, `ESTI_OPENAI_MODEL_QUICK` or `ESTI_OPENAI_MODEL_COMPLEX` to the same file. Restart Esti after changing it.
