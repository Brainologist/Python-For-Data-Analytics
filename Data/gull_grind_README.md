# Gull & Grind Café & Creamery: daily sales data

*Gull & Grind* is a fictional chain of five coffee and ice-cream shops in the Niagara region. The data are **simulated**: a program generated them to behave like real point-of-sale data from a small food-service chain. The store locations, Ontario holidays, Brock's academic calendar and local festivals are modelled on the real ones, but every sales figure is made up and event dates are approximate.

## Files

| File | What it holds |
| --- | --- |
| `gull_grind_daily_sales.csv` | One row per store per day, 2022-01-01 to 2025-12-31 (6,438 rows) |
| `gull_grind_stores.csv` | One row per store: type, opening date, seats and map coordinates |
| `gull_grind_calendar_2026.csv` | The plan for 2026: which days each store will be open, planned promotions, holidays, events and Brock's session. It has no weather and no sales, because those have not happened yet. |

## Columns in `gull_grind_daily_sales.csv`

| Column | Meaning |
| --- | --- |
| `date` | Calendar day |
| `store_id`, `store_name` | Which store (`S01` to `S05`) |
| `open` | 1 if the store was open that day, 0 if it was closed |
| `holiday` | Name of the Ontario holiday, blank otherwise |
| `event` | Regional event on that day (`Henley Regatta`, `Grape & Wine Festival`, `Icewine Festival`), blank otherwise |
| `brock_session` | Brock University's calendar that day: `classes`, `reading_week`, `exams`, `summer_session` or `break` |
| `promo` | 1 if the store ran an app promotion that day (10% off coffee), 0 otherwise |
| `temp_high_c` | Daily high temperature in the region, °C |
| `precip_mm` | Rain or snow that day, mm |
| `weather` | `sunny`, `cloudy`, `rain` or `snow` |
| `customers` | Number of customer transactions |
| `coffee_sales`, `ice_cream_sales`, `food_sales` | Sales by product category, CAD |
| `total_sales` | Sum of the three categories, CAD |
| `staff_hours` | Paid staff hours scheduled for that day |

Weather is one regional series, so it is the same for every store on a given day. Closed days are recorded with zero customers, zero sales and zero staff hours.

## Things management wants you to know

- **The stores are different businesses.** Downtown serves office workers, Port Dalhousie is a seasonal lakeside shop, Niagara-on-the-Lake and Niagara Falls serve tourists, and the Brock store lives on the academic calendar. Look at each one before you build anything that treats them alike.
- **Port Dalhousie is seasonal.** It opens in April and closes at the end of October.
- **Niagara Falls is new.** It opened on 2024-05-17, so it has much less history than the others.
- **Menu prices change from time to time.** The next increase is planned for **2026-04-01: +3% on all items.**
- **The data are not perfectly clean.** A few days have missing values. Find them and decide what to do about them before you model.

## The question

Gull & Grind wants a tool that helps a store manager plan. At a minimum, your app should let a user explore the history of each store and produce a forecast for 2026 based on `gull_grind_calendar_2026.csv`. Useful forecasts include daily or weekly sales, customers to plan staffing, and ice-cream sales to plan stock. A forecast that changes with the weather the user expects is more useful than one that does not.
