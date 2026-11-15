# Money Tracker 💰

A full-stack personal finance application for tracking income, expenses, budgets, assets and savings — with smart filtering and monthly spending insights.

## Features
- **Smart Amount Calculator**: Type sums/expressions straight into the amount box (`76+133+45`, `1,5tr + 200k`, `200k*3`) and the total is evaluated live, then stored as a single amount.
- **Auto Category Suggestion**: As you type a description, the app learns from your transaction history and pre-selects the matching category (e.g. `grab đi làm` -> Di chuyển).
- **Monthly Dashboard**: Balance, income/expense totals and category chart for the selected month.
- **Smart Filters**: Filter transactions by period (this month, last month, 3/6 months, this year, all time, custom range), type, category, amount range, keyword and sorting — with live totals for the filtered set.
- **Spending Ranking**: See which month was spent the most, how far it is from your monthly average and which category caused it.
- **Assets & Savings Tracking**: Monitor liquid assets and long-term savings with time-based progress tracking.
- **Daily Journal**: Record daily thoughts and financial notes with custom titles and search functionality.
- **Budget Manager**: Set and track monthly spending limits by category.
- **Visual Analytics**: Interactive charts and detailed monthly reports.
- **Responsive Design**: Modern, glassmorphic UI with dynamic backgrounds and micro-animations.

## Setup Instructions

### 1. Prerequisites
- Python 3.8+

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run the Application
Run from the folder that contains the `money_tracker` package (one level above this README):
```bash
cd ..
py -m money_tracker.web.app
```
Visit `http://127.0.0.1:5000` in your browser.

On Windows you can also double-click `run_app.bat` (desktop window) or `run_browser.bat` (browser) in that folder — both start the app through `launcher.py`.

## Smart Filters & Insights API
| Endpoint | Purpose |
| --- | --- |
| `GET /api/data?month=YYYY-MM` | Month dashboard data + the list of available months |
| `GET /api/transactions/filter` | Filter transactions: `from`, `to` (month or date), repeatable `month`, `type`, `category`, `min`, `max`, `q`, `sort`, `limit` — returns the rows plus an aggregated summary |
| `GET /api/spending-insights?months=12` | Monthly spending ranking (heaviest month, gap vs. the average, top category, transaction count) |
| `GET /api/suggest-category?q=grab+đi+làm&type=expense` | Suggest the most likely category for a description, learned from past transactions (returns `category`, `confidence`, `confident`, `matched_description`) |
| `GET /api/available-months` | Months that contain transactions |
| `GET /export` | Excel-friendly CSV download. Accepts the same filter params as the filter API, so the file matches what is on screen; without params it exports the whole history. The file name reflects the range (`transactions_2026-09.csv`, `transactions_2026-05_to_2026-09_expense.csv`, `transactions_all.csv`) |

Transfers between the user's own assets (category `Transfer`) are excluded from the spending ranking because both legs cancel out; they are still visible in the transaction list.

## Tests
```bash
py tests/test_smart_filters.py
py tests/test_smart_features.py
node tests/test_amount_expression.js
```
The Python checks run against a throw-away SQLite database, so `money_tracker.db` is never modified. The Node check exercises the real amount-expression helpers extracted from `web/static/js/script.js`.

