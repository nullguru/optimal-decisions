# Resale backtest — 2026-12-18

**Data:** 1279 real listings (Spinny API + Cars24 model pages, fetched 2026-12-18), each matched to today's ex-showroom price of the closest variant on CarWale. Dropped: {'model not priced new today': 510, 'no variant with that fuel on sale today': 167}.

**Question asked of the model:** a car that costs X new today — what is it worth after N years and K km? Compared with the real asking price (dealer retail, today's rupees).

**Method:** stable 70/30 split by listing id. Calibration (an age curve, brand-tier and per-model factors) is fitted on 749 training listings with an exact trim match; every number below is on the 352 held-out listings.

## Headline (held-out)

| | before | after |
|---|---:|---:|
| MAPE | 23.4% | 13.9% |
| median abs. error | 23.1% | 11.4% |
| within ±10% | 20.2% | 45.2% |
| within ±20% | 41.8% | 77.6% |
| median bias (model − actual) | -21.7% | 0.7% |
| actual / model, p10 – p90 | 0.964 – 1.654 | 0.814 – 1.25 |

The app's resale range now uses the held-out p10–p90 band: **×0.814 to ×1.25**.

## Cross-source check (fit on one site, test on the other)

| | n | MAPE | within ±20% | median actual/model |
|---|---:|---:|---:|---:|
| fit spinny, test cars24 | 754 | 20.0% | 61.3% | 0.94 |
| fit cars24, test spinny | 525 | 14.4% | 72.4% | 1.134 |

## Fitted calibration

Age factors (multiply the old model): 1y ×1.1293 (n=20), 2y ×1.2143 (n=51), 3y ×1.2794 (n=100), 4y ×1.2932 (n=122), 5y ×1.262 (n=70), 6y ×1.2209 (n=51), 7y ×1.2055 (n=58), 8y ×1.2009 (n=61), 9y ×1.1727 (n=69), 10y ×1.0945 (n=40), 12y ×1.0789 (n=70), 14y ×1.1168 (n=29)

Brand-tier factors: average ×1.0496 (n=110), excellent ×0.9905 (n=290), good ×1.0809 (n=272), poor ×1.1533 (n=77)

Model factors (on top of the tier; shrunk toward 1): honda city ×0.8801 (n=23), hyundai creta ×0.8599 (n=52), hyundai i20 ×1.0783 (n=59), jeep compass ×1.0806 (n=58), kia seltos ×1.0287 (n=58), mahindra xuv700 ×1.089 (n=31), maruti baleno ×0.9994 (n=63), maruti brezza ×1.0113 (n=33), maruti dzire ×0.9741 (n=55), maruti swift ×0.9643 (n=51), maruti wagon r ×1.0396 (n=41), mg hector ×0.9833 (n=35), tata nexon ×1.0437 (n=61)

## Breakdowns (held-out)

### By site

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| cars24 | 214 | 21.2% | 14.9% | 50.5% | 77.6% | 0.951 |
| spinny | 138 | 26.9% | 12.4% | 28.3% | 77.5% | 1.057 |

### By age

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| 0-2y | 31 | 23.6% | 13.9% | 38.7% | 77.4% | 0.973 |
| 11y+ | 32 | 23.4% | 24.9% | 56.2% | 56.2% | 0.872 |
| 3-4y | 96 | 22.7% | 12.1% | 40.6% | 85.4% | 0.961 |
| 5-7y | 122 | 25.4% | 12.4% | 35.2% | 77.0% | 1.052 |
| 8-10y | 71 | 21.0% | 14.0% | 49.3% | 77.5% | 1.009 |

### By brand tier

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| average | 66 | 28.6% | 14.2% | 21.2% | 71.2% | 1.079 |
| excellent | 90 | 15.2% | 9.6% | 68.9% | 91.1% | 0.977 |
| good | 168 | 23.9% | 16.6% | 41.1% | 70.2% | 0.967 |
| poor | 28 | 34.7% | 11.2% | 7.1% | 92.9% | 1.064 |

### By price match

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| approx price | 82 | 28.0% | 19.3% | 25.6% | 62.2% | 1.002 |
| exact trim | 270 | 22.0% | 12.3% | 46.7% | 82.2% | 0.989 |

### By model

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| honda amaze | 2 | 28.9% | 8.0% | 0.0% | 100.0% | 1.053 |
| honda city | 28 | 20.5% | 27.3% | 67.9% | 42.9% | 0.812 |
| hyundai aura | 1 | 20.6% | 6.8% | 0.0% | 100.0% | 0.936 |
| hyundai creta | 24 | 16.2% | 14.2% | 66.7% | 75.0% | 0.974 |
| hyundai grand i10 nios | 6 | 34.1% | 12.3% | 0.0% | 66.7% | 1.116 |
| hyundai i20 | 24 | 25.7% | 17.0% | 37.5% | 62.5% | 0.962 |
| hyundai venue | 29 | 23.0% | 13.5% | 41.4% | 79.3% | 0.977 |
| jeep compass | 24 | 34.7% | 11.6% | 8.3% | 91.7% | 1.064 |
| kia seltos | 24 | 27.9% | 10.4% | 16.7% | 87.5% | 1.054 |
| kia sonet | 4 | 42.3% | 24.5% | 0.0% | 25.0% | 1.346 |
| mahindra scorpio n | 1 | 35.1% | 10.3% | 0.0% | 100.0% | 1.114 |
| mahindra xuv 3xo | 1 | 28.4% | 3.7% | 0.0% | 100.0% | 1.039 |
| mahindra xuv700 | 10 | 38.0% | 10.0% | 0.0% | 90.0% | 1.062 |
| maruti baleno | 25 | 16.1% | 7.5% | 68.0% | 100.0% | 0.982 |
| maruti brezza | 6 | 15.9% | 8.7% | 66.7% | 83.3% | 0.951 |
| maruti dzire | 15 | 12.4% | 11.8% | 73.3% | 80.0% | 0.951 |
| maruti grand vitara | 1 | 15.9% | 7.1% | 100.0% | 100.0% | 0.934 |
| maruti swift | 23 | 16.4% | 10.7% | 56.5% | 87.0% | 1.01 |
| maruti wagon r | 13 | 13.0% | 10.2% | 84.6% | 92.3% | 0.949 |
| mg hector | 19 | 17.3% | 9.7% | 52.6% | 89.5% | 0.946 |
| renault kiger | 4 | 34.8% | 16.3% | 0.0% | 50.0% | 1.222 |
| renault kwid | 15 | 38.6% | 22.7% | 0.0% | 40.0% | 1.317 |
| skoda slavia | 2 | 34.1% | 12.3% | 0.0% | 100.0% | 1.04 |
| tata altroz | 13 | 23.2% | 12.3% | 38.5% | 76.9% | 0.969 |
| tata harrier | 1 | 14.6% | 58.4% | 100.0% | 0.0% | 0.631 |
| tata nexon | 19 | 24.5% | 19.4% | 31.6% | 68.4% | 0.95 |
| tata punch | 4 | 29.4% | 9.3% | 25.0% | 100.0% | 1.076 |
| tata tiago | 5 | 29.8% | 8.9% | 0.0% | 100.0% | 1.109 |
| toyota glanza | 1 | 3.6% | 19.9% | 100.0% | 100.0% | 0.834 |
| toyota innova crysta | 5 | 20.2% | 7.7% | 60.0% | 100.0% | 1.038 |
| toyota urban cruiser hyryder | 1 | 18.0% | 4.4% | 100.0% | 100.0% | 0.958 |
| volkswagen taigun | 1 | 34.4% | 2.7% | 0.0% | 100.0% | 1.028 |
| volkswagen virtus | 1 | 35.9% | 8.0% | 0.0% | 100.0% | 1.087 |

## Caveats

- Asking prices are dealer retail. An owner selling gets less; the app subtracts an adjustable dealer spread (default 12%), which these listings cannot measure.
- New prices are today's, so this measures value in today's rupees. A car bought years ago cost less in rupees then (inflation), and small cars got cheaper after the Sept 2025 GST cut.
- Where a trim is no longer sold (e.g. Hyundai's SX → HX rename), the new price is the middle of the range for that fuel and gearbox ("approx price" above).
- Running costs (fuel, insurance, servicing) cannot be backtested from listings.
- One snapshot in time; used-car prices move with the market.
