"""Generate the synthetic Gull & Grind daily sales dataset (ECON 2P36 final project).

Gull & Grind Cafe & Creamery is a fictional chain of five coffee and ice-cream
shops in the Niagara region. Each row is one store on one day.

Files written (next to this script):
  gull_grind_daily_sales.csv           2022-01-01 to 2025-12-31, for students
  gull_grind_stores.csv                one row per store (type, opening date, map coordinates)
  gull_grind_calendar_2026.csv         planned 2026 calendar: open days, promotions,
                                       holidays, events, Brock session (no weather, no sales)
  instructor_only/gull_grind_2026_actuals.csv
                                       the 2026 "future", same columns as the daily file,
                                       for scoring student forecasts. Do NOT publish.

Data-generating process (what students can discover; see INSTRUCTOR_NOTES.md):

  customers ~ Poisson(mean), with mean =
      store base level
    x day-of-week profile (commuter, waterfront, tourist and campus stores differ)
    x month-of-year profile (tourist stores very seasonal; waterfront closed Nov-Mar)
    x Brock session effect (campus store only: classes, reading week, exams, summer, break)
    x weather: hotter-than-normal days help outdoor stores, rain hurts them, snow hurts downtown
    x holiday effect (downtown and campus lose customers, tourist stores gain)
    x event effect (Henley Regatta, Grape & Wine Festival, Icewine Festival)
    x promotion day (+10% to +15%)
    x chain-wide growth of ~3.5% per year
    x early-2022 pandemic restrictions (Jan-Mar 2022)
    x downtown competitor opening 2024-09-16 (-14%, permanent)
    x new Niagara Falls store ramp-up after its 2024-05-17 opening
    x day-level noise (lognormal, sd 0.10)

  coffee / ice-cream / food buyers ~ Binomial(customers, attach rate)
      ice-cream attach rate is an S-curve in temperature (nonlinear!)
  sales = buyers x average ticket; menu prices step up on fixed dates
      (2022-06-01 +6%, 2023-03-01 +5%, 2024-04-01 +4%, 2025-05-01 +3%,
       2026-04-01 +3%, announced in the README)
  staff_hours = manager's schedule: expected demand / productivity, rounded,
      set before the weather is known

Data-quality features: 8 store-days with a point-of-sale outage (sales missing
while open), 7 days with a missing temperature reading, a two-week downtown
renovation closure in Feb 2023, closed days recorded as zeros.

Run:  python generate_gull_grind.py
"""

from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.easter import easter

SEED = 2036_2
rng = np.random.default_rng(SEED)

START = pd.Timestamp('2022-01-01')
HISTORY_END = pd.Timestamp('2025-12-31')
END = pd.Timestamp('2026-12-31')
dates = pd.date_range(START, END, freq='D')


# ---------------------------------------------------------------- calendar
def nth_weekday(year, month, weekday, n):
    """n-th given weekday (Mon=0) of a month."""
    first = pd.Timestamp(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + pd.Timedelta(days=offset + 7 * (n - 1))


def ontario_holidays(year):
    victoria = pd.Timestamp(year, 5, 24)
    victoria -= pd.Timedelta(days=victoria.weekday())  # Monday on or before May 24
    return {
        pd.Timestamp(year, 1, 1): "New Year's Day",
        nth_weekday(year, 2, 0, 3): 'Family Day',
        pd.Timestamp(easter(year)) - pd.Timedelta(days=2): 'Good Friday',
        victoria: 'Victoria Day',
        pd.Timestamp(year, 7, 1): 'Canada Day',
        nth_weekday(year, 8, 0, 1): 'Civic Holiday',
        nth_weekday(year, 9, 0, 1): 'Labour Day',
        nth_weekday(year, 10, 0, 2): 'Thanksgiving',
        pd.Timestamp(year, 12, 25): 'Christmas Day',
        pd.Timestamp(year, 12, 26): 'Boxing Day',
    }


def regional_events(year):
    events = {}
    civic = nth_weekday(year, 8, 0, 1)
    for k in range(2, 7):                       # Wed-Sun after the Civic Holiday
        events[civic + pd.Timedelta(days=k)] = 'Henley Regatta'
    last_sunday = pd.Timestamp(year, 9, 30)
    last_sunday -= pd.Timedelta(days=(last_sunday.weekday() - 6) % 7)
    for weekend_end in (last_sunday - pd.Timedelta(days=7), last_sunday):
        for k in (2, 1, 0):                     # Fri-Sun
            events[weekend_end - pd.Timedelta(days=k)] = 'Grape & Wine Festival'
    for n in (3, 4):                            # 3rd and 4th weekends of January
        sunday = nth_weekday(year, 1, 6, n)
        for k in (2, 1, 0):
            events[sunday - pd.Timedelta(days=k)] = 'Icewine Festival'
    return events


def brock_session(day):
    y = day.year
    labour = nth_weekday(y, 9, 0, 1)
    thanksgiving = nth_weekday(y, 10, 0, 2)
    family = nth_weekday(y, 2, 0, 3)
    winter_start = pd.Timestamp(y, 1, 6)
    while winter_start.weekday() > 4:
        winter_start += pd.Timedelta(days=1)
    first_april_friday = nth_weekday(y, 4, 4, 1)

    if thanksgiving <= day <= thanksgiving + pd.Timedelta(days=4):
        return 'reading_week'
    if family <= day <= family + pd.Timedelta(days=4):
        return 'reading_week'
    if labour + pd.Timedelta(days=2) <= day <= pd.Timestamp(y, 12, 5):
        return 'classes'
    if pd.Timestamp(y, 12, 7) <= day <= pd.Timestamp(y, 12, 20):
        return 'exams'
    if winter_start <= day <= first_april_friday:
        return 'classes'
    if first_april_friday + pd.Timedelta(days=3) <= day <= pd.Timestamp(y, 4, 25):
        return 'exams'
    if pd.Timestamp(y, 5, 4) <= day <= pd.Timestamp(y, 8, 14):
        return 'summer_session'
    return 'break'


holidays, events = {}, {}
for year in range(START.year, END.year + 1):
    holidays.update(ontario_holidays(year))
    events.update(regional_events(year))

calendar = pd.DataFrame({'date': dates})
calendar['holiday'] = calendar['date'].map(holidays)
calendar['event'] = calendar['date'].map(events)
calendar['brock_session'] = calendar['date'].map(brock_session)

# ---------------------------------------------------------------- weather
# One regional series (St. Catharines-like climate): daily high temperature
# with AR(1) anomalies, and a two-state Markov chain for wet days.
doy = calendar['date'].dt.dayofyear.to_numpy()
normal_high = 13.5 + 14.0 * np.sin(2 * np.pi * (doy - 110) / 365.25)
anomaly_sd = 3.0 + 1.3 * np.cos(2 * np.pi * (doy - 15) / 365.25)   # winters more variable
anomaly = np.zeros(len(dates))
for i in range(1, len(dates)):
    anomaly[i] = 0.7 * anomaly[i - 1] + rng.normal(0, anomaly_sd[i] * np.sqrt(1 - 0.7 ** 2))
temp_high = normal_high + anomaly

wet = np.zeros(len(dates), dtype=bool)
for i in range(1, len(dates)):
    p_wet = 0.50 if wet[i - 1] else 0.27
    wet[i] = rng.random() < p_wet
precip = np.where(wet, rng.gamma(0.8, 6.5, len(dates)), 0.0).round(1)
wet = precip >= 0.5
precip[~wet] = 0.0

condition = np.where(rng.random(len(dates)) < 0.55, 'sunny', 'cloudy').astype(object)
condition[wet & (temp_high > 1)] = 'rain'
condition[wet & (temp_high <= 1)] = 'snow'

calendar['temp_high_c'] = temp_high.round(1)
calendar['precip_mm'] = precip
calendar['weather'] = condition
calendar['_normal_high'] = normal_high

# ---------------------------------------------------------------- stores
STORES = pd.DataFrame([
    # id,  name,                          area,                 type,         opened,       seats, lat,     lon,      seasonal
    ('S01', 'Downtown St. Catharines', 'St. Catharines', 'commuter', '2019-03-01', 32, 43.1594, -79.2469, 'no'),
    ('S02', 'Port Dalhousie Waterfront', 'St. Catharines', 'waterfront', '2020-05-15', 18, 43.2007, -79.2668, 'yes'),
    ('S03', 'Niagara-on-the-Lake', 'Niagara-on-the-Lake', 'tourist', '2018-06-01', 24, 43.2549, -79.0726, 'no'),
    ('S04', 'Brock University Campus', 'St. Catharines', 'campus', '2021-09-01', 40, 43.1176, -79.2477, 'no'),
    ('S05', 'Niagara Falls Clifton Hill', 'Niagara Falls', 'tourist', '2024-05-17', 36, 43.0912, -79.0755, 'no'),
], columns=['store_id', 'store_name', 'area', 'store_type', 'opened', 'seats', 'latitude', 'longitude', 'seasonal'])

MONTHS_FLAT = [1.0] * 12
PARAMS = {
    #        base  day-of-week Mon..Sun                       month Jan..Dec
    'S01': dict(base=360, dow=[1.05, 1.05, 1.08, 1.08, 1.12, 0.85, 0.62],
                month=[0.94, 0.95, 0.97, 0.99, 1.02, 1.05, 1.06, 1.05, 1.01, 1.0, 0.98, 1.0],
                temp=0.006, rain=0.90, snow=0.85, holiday=0.55, ice=0.50, coffee=0.82, food=0.38,
                productivity=20, min_hours=16),
    'S02': dict(base=260, dow=[0.85, 0.80, 0.85, 0.90, 1.10, 1.55, 1.45],
                month=[0, 0, 0, 0.55, 0.75, 1.0, 1.25, 1.20, 0.85, 0.60, 0, 0],
                temp=0.040, rain=0.55, snow=0.80, holiday=1.50, ice=1.00, coffee=0.45, food=0.30,
                productivity=18, min_hours=12),
    'S03': dict(base=300, dow=[0.80, 0.78, 0.82, 0.88, 1.10, 1.50, 1.35],
                month=[0.55, 0.55, 0.65, 0.80, 1.0, 1.15, 1.30, 1.30, 1.15, 1.05, 0.75, 0.95],
                temp=0.015, rain=0.80, snow=0.85, holiday=1.30, ice=0.85, coffee=0.60, food=0.42,
                productivity=19, min_hours=16),
    'S04': dict(base=520, dow=[1.05, 1.08, 1.05, 1.00, 0.82, 0, 0],
                month=MONTHS_FLAT,
                temp=0.0, rain=0.97, snow=0.90, holiday=0.0, ice=0.35, coffee=0.88, food=0.45,
                productivity=26, min_hours=16),
    'S05': dict(base=380, dow=[0.90, 0.85, 0.88, 0.92, 1.10, 1.45, 1.30],
                month=[0.35, 0.40, 0.50, 0.65, 0.90, 1.15, 1.40, 1.40, 1.05, 0.85, 0.60, 0.60],
                temp=0.020, rain=0.75, snow=0.85, holiday=1.40, ice=1.00, coffee=0.50, food=0.35,
                productivity=20, min_hours=16),
}
SESSION_EFFECT = {'classes': 1.0, 'reading_week': 0.45, 'exams': 0.85, 'summer_session': 0.30, 'break': 0.20}
EVENT_EFFECT = {
    'Henley Regatta': {'S02': 2.10, 'S01': 1.05},
    'Grape & Wine Festival': {'S03': 1.35, 'S01': 1.25, 'S05': 1.10},
    'Icewine Festival': {'S03': 1.60, 'S05': 1.15},
}
PRICE_STEPS = [('2022-06-01', 1.06), ('2023-03-01', 1.05), ('2024-04-01', 1.04),
               ('2025-05-01', 1.03), ('2026-04-01', 1.03)]
TICKET = {'coffee': 4.60, 'ice_cream': 6.40, 'food': 5.20}

price_index = np.ones(len(dates))
for step_date, factor in PRICE_STEPS:
    price_index[calendar['date'].to_numpy() >= np.datetime64(step_date)] *= factor

years = ((calendar['date'] - START).dt.days / 365.25).to_numpy()
growth = 1.035 ** years
pandemic = np.ones(len(dates))
d = calendar['date']
pandemic[(d >= '2022-01-01') & (d <= '2022-01-30')] = 0.65
pandemic[(d >= '2022-01-31') & (d <= '2022-02-28')] = 0.85
pandemic[(d >= '2022-03-01') & (d <= '2022-03-20')] = 0.93


def logistic(z):
    return 1 / (1 + np.exp(-z))


frames = []
for _, store in STORES.iterrows():
    sid = store['store_id']
    p = PARAMS[sid]
    cal = calendar.copy()
    n = len(cal)
    dow = cal['date'].dt.dayofweek.to_numpy()
    month = cal['date'].dt.month.to_numpy()
    md = cal['date'].dt.strftime('%m-%d')

    # --- open / closed
    is_open = np.ones(n, dtype=bool)
    is_open &= (cal['date'] >= store['opened']).to_numpy()
    is_open &= (md != '12-25').to_numpy()
    if sid == 'S01':
        is_open &= (md != '01-01').to_numpy()
        is_open &= ~((cal['date'] >= '2023-02-13') & (cal['date'] <= '2023-02-26')).to_numpy()
    if sid == 'S02':
        is_open &= np.isin(month, [4, 5, 6, 7, 8, 9, 10])
    if sid == 'S04':
        is_open &= dow < 5
        is_open &= cal['holiday'].isna().to_numpy()
        is_open &= ~((md >= '12-22') | (md <= '01-02')).to_numpy()

    # --- promotions: planned app-promo days, mostly Tue/Wed
    promo_prob = np.where(np.isin(dow, [1, 2]), 0.16, 0.03)
    promo = (rng.random(n) < promo_prob) & is_open
    promo &= cal['holiday'].isna().to_numpy() & cal['event'].isna().to_numpy()

    # --- expected customers
    mean = p['base'] * np.array(p['dow'])[dow] * np.array(p['month'])[month - 1]
    mean = mean * growth * pandemic
    if sid == 'S04':
        session = cal['brock_session'].map(SESSION_EFFECT).to_numpy()
        labour = cal['date'].map(lambda x: nth_weekday(x.year, 9, 0, 1))
        first_weeks = ((cal['date'] - labour).dt.days.between(2, 15)).to_numpy()
        session = np.where(first_weeks, 1.20, session)
        mean = mean * session
    if sid == 'S01':
        mean = mean * np.where(cal['date'] >= '2024-09-16', 0.86, 1.0)
    if sid == 'S05':
        days_open = (cal['date'] - pd.Timestamp(store['opened'])).dt.days.clip(lower=0).to_numpy()
        mean = mean * (1 - 0.40 * np.exp(-days_open / 60))

    holiday_mult = np.where(cal['holiday'].notna(), p['holiday'] if p['holiday'] > 0 else 1.0, 1.0)
    event_mult = cal['event'].map(lambda e: EVENT_EFFECT.get(e, {}).get(sid, 1.0) if isinstance(e, str) else 1.0).to_numpy()
    plan_mean = mean * holiday_mult * event_mult * np.where(promo, 1.15 if sid in ('S01', 'S04') else 1.10, 1.0)

    # weather is only known on the day
    temp_dev = np.clip(cal['temp_high_c'].to_numpy() - cal['_normal_high'].to_numpy(), -12, 12)
    weather_mult = np.exp(p['temp'] * temp_dev)
    weather_mult *= np.where(cal['weather'].eq('rain') & (cal['precip_mm'] >= 2), p['rain'], 1.0)
    weather_mult *= np.where(cal['weather'].eq('rain') & (cal['precip_mm'] < 2), (1 + p['rain']) / 2, 1.0)
    weather_mult *= np.where(cal['weather'].eq('snow') & (cal['precip_mm'] >= 5), p['snow'], 1.0)

    actual_mean = plan_mean * weather_mult * rng.lognormal(0, 0.10, n)
    customers = np.where(is_open, rng.poisson(np.maximum(actual_mean, 0)), 0)

    # --- baskets
    temp = cal['temp_high_c'].to_numpy()
    ice_rate = p['ice'] * (0.04 + 0.60 * logistic((temp - 23) / 3.5))
    coffee_rate = p['coffee'] * (1 - 0.12 * logistic((temp - 25) / 3))
    if sid == 'S04':
        coffee_rate = np.where(cal['brock_session'].eq('exams'), 0.95, coffee_rate)
    weekend = dow >= 5
    food_rate = p['food'] * np.where(weekend & (sid in ('S02', 'S03', 'S05')), 1.10, 1.0)

    coffee_buyers = rng.binomial(customers, np.clip(coffee_rate, 0, 1))
    ice_buyers = rng.binomial(customers, np.clip(ice_rate, 0, 1))
    food_buyers = rng.binomial(customers, np.clip(food_rate, 0, 1))

    promo_price = np.where(promo, 0.90, 1.0)
    coffee_sales = coffee_buyers * TICKET['coffee'] * price_index * promo_price * rng.lognormal(0, 0.03, n)
    ice_sales = ice_buyers * TICKET['ice_cream'] * price_index * rng.lognormal(0, 0.04, n)
    food_sales = food_buyers * TICKET['food'] * price_index * rng.lognormal(0, 0.04, n)

    # --- staff schedule, set in advance from planned demand (no weather)
    expected = plan_mean * rng.lognormal(0, 0.08, n)
    staff = np.maximum(p['min_hours'], np.round(expected / p['productivity'] * 2) / 2)
    staff = np.where(is_open, staff, 0.0)

    out = pd.DataFrame({
        'date': cal['date'],
        'store_id': sid,
        'store_name': store['store_name'],
        'open': is_open.astype(int),
        'holiday': cal['holiday'],
        'event': cal['event'],
        'brock_session': cal['brock_session'],
        'promo': promo.astype(int),
        'temp_high_c': cal['temp_high_c'],
        'precip_mm': cal['precip_mm'],
        'weather': cal['weather'],
        'customers': customers,
        'coffee_sales': coffee_sales.round(2),
        'ice_cream_sales': ice_sales.round(2),
        'food_sales': food_sales.round(2),
        'staff_hours': staff,
    })
    out = out[out['date'] >= store['opened']]
    frames.append(out)

daily = pd.concat(frames, ignore_index=True)
daily['total_sales'] = (daily['coffee_sales'] + daily['ice_cream_sales'] + daily['food_sales']).round(2)
daily = daily[['date', 'store_id', 'store_name', 'open', 'holiday', 'event', 'brock_session', 'promo',
               'temp_high_c', 'precip_mm', 'weather', 'customers', 'coffee_sales', 'ice_cream_sales',
               'food_sales', 'total_sales', 'staff_hours']]
daily = daily.sort_values(['date', 'store_id']).reset_index(drop=True)

history = daily[daily['date'] <= HISTORY_END].copy()
future = daily[daily['date'] > HISTORY_END].copy()

# --- data-quality features (history only)
sales_cols = ['customers', 'coffee_sales', 'ice_cream_sales', 'food_sales', 'total_sales']
history[sales_cols] = history[sales_cols].astype(float)
outages = history[history['open'] == 1].sample(8, random_state=7).index
history.loc[outages, sales_cols] = np.nan
missing_temp_days = rng.choice(history['date'].unique(), 7, replace=False)
history.loc[history['date'].isin(missing_temp_days), 'temp_high_c'] = np.nan
history['customers'] = history['customers'].astype('Int64')

# ---------------------------------------------------------------- write
here = Path(__file__).parent
(here / 'instructor_only').mkdir(exist_ok=True)
fmt = dict(index=False, date_format='%Y-%m-%d')
history.to_csv(here / 'gull_grind_daily_sales.csv', **fmt)
STORES.to_csv(here / 'gull_grind_stores.csv', index=False)
future[['date', 'store_id', 'store_name', 'open', 'holiday', 'event', 'brock_session', 'promo']].to_csv(
    here / 'gull_grind_calendar_2026.csv', **fmt)
future.to_csv(here / 'instructor_only' / 'gull_grind_2026_actuals.csv', **fmt)

print(f'History: {len(history):,} store-days  |  2026 calendar/actuals: {len(future):,} store-days')
