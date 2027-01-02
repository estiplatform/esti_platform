# Esti

Esti turns a construction tender package into a priced BOQ. You add the drawings (PDF), specifications, price form and any takeoff you already have. Esti lists the work, measures it, prices every line for Canada and North America, and gives you Excel and Word files.

It runs on your own computer. Your tender files stay in the `data` folder. Only the parts the AI needs to read are sent to OpenAI.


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

## Folders

### `server`

Runs Esti on your computer, saves your data and talks to OpenAI.

- `index.js`: starts the local server and answers the requests from the website
- `store.js`: saves and reads tenders, items and uploaded files
- `ai.js`: sends questions and drawing pictures to OpenAI and returns the answers

### `src`

The website you see in the browser. The files directly inside it start the app and hold it together.

- `main.jsx`: starts the app and shows the header and the current page
- `state.js`: holds the open tender and saves changes
- `actions.js`: what the main buttons do, such as adding files, building the estimate and downloading
- `app.css`: the black and white design
- `pdf.worker.js`: the PDF reader that opens the drawings

### `src/components`

Parts of the screen that several pages share.

- `ui.jsx`: buttons, inputs, messages, progress bars and the file drop area
- `Item.jsx`: the window for editing one estimate item

### `src/engine`

Does the takeoff, pricing and file work.

- `pipeline.js`: runs the steps of an estimate in order
- `ai.js`: the questions Esti asks the AI
- `local.js`: work done by code, such as sorting files, finding scales and importing a takeoff
- `calc.js`: quantities, prices, markups, tax and totals
- `files.js`: reads PDF and Excel files and turns drawing sheets into pictures
- `exports.js`: makes the Excel and Word files

### `src/pages`

The pages of the website.

- `Home.jsx`: the home page
- `Tenders.jsx`: the tender list, your rates and the settings
- `Tender.jsx`: one tender and its tabs, such as Package, Estimate, Review and RFIs
- `Drawings.jsx`: the drawing viewer and measuring tools

### `src/platform`

Connects the website to the place where it runs.

- `index.js`: picks the right connection
- `local.js`: the connection to the server on your computer
- `claude.js`: the connection when Esti runs inside Claude
- `json.js`: reads the AI's answers as data

### `tests`

Automatic checks that Esti works correctly.

- `engine.test.js`: checks calculations, scales, sheet numbers and takeoff import
- `server.test.js`: checks saving, files and the local server's safety rules
- `ai.test.js`: checks the OpenAI connection
