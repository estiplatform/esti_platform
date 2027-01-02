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


