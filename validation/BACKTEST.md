# Resale backtest — 2026-12-18

**Data:** 1390 real listings (Spinny API + Cars24 model pages, fetched 2026-12-18), each matched to today's ex-showroom price of the closest variant on CarWale. Dropped: {'model not priced new today': 571, 'no variant with that fuel on sale today': 168}.

**Question asked of the model:** a car that costs X new today — what is it worth after N years and K km? Compared with the real asking price (dealer retail, today's rupees).

**Method:** stable 70/30 split by listing id. Calibration (an age curve, brand-tier and per-model factors) is fitted on 822 training listings with an exact trim match; every number below is on the 385 held-out listings.

## Headline (held-out)

| | before | after |
|---|---:|---:|
| MAPE | 24.4% | 15.6% |
| median abs. error | 23.4% | 11.9% |
| within ±10% | 20.5% | 43.9% |
| within ±20% | 41.0% | 74.0% |
| median bias (model − actual) | -20.6% | 1.4% |
| actual / model, p10 – p90 | 0.916 – 1.644 | 0.779 – 1.249 |

The app's resale range now uses the held-out p10–p90 band: **×0.779 to ×1.249**.

## Cross-source check (fit on one site, test on the other)

| | n | MAPE | within ±20% | median actual/model |
|---|---:|---:|---:|---:|
| fit spinny, test cars24 | 865 | 22.0% | 59.9% | 0.929 |
| fit cars24, test spinny | 525 | 14.6% | 71.6% | 1.131 |

## Fitted calibration

Age factors (multiply the old model): 1y ×1.1384 (n=23), 2y ×1.2175 (n=60), 3y ×1.2814 (n=107), 4y ×1.2947 (n=126), 5y ×1.2621 (n=74), 6y ×1.2199 (n=52), 7y ×1.1965 (n=59), 8y ×1.1818 (n=65), 9y ×1.1518 (n=76), 10y ×1.0792 (n=44), 12y ×1.0665 (n=84), 14y ×1.0954 (n=44)

Brand-tier factors: average ×1.0516 (n=110), excellent ×0.9827 (n=350), good ×1.0864 (n=285), poor ×1.1605 (n=77)

Model factors (on top of the tier; shrunk toward 1): honda city ×0.8828 (n=23), hyundai creta ×0.8636 (n=52), hyundai i20 ×1.0829 (n=59), jeep compass ×1.0856 (n=58), kia seltos ×1.0285 (n=58), mahindra xuv700 ×1.0876 (n=33), maruti baleno ×1.0068 (n=63), maruti brezza ×1.0143 (n=33), maruti dzire ×0.9878 (n=55), maruti swift ×0.973 (n=51), maruti wagon r ×1.05 (n=41), mg hector ×0.9821 (n=35), tata nexon ×1.0396 (n=61), toyota fortuner ×0.9429 (n=57)

## Breakdowns (held-out)

### By site

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| cars24 | 247 | 23.1% | 17.3% | 48.2% | 71.3% | 0.948 |
| spinny | 138 | 26.9% | 12.5% | 28.3% | 79.0% | 1.057 |

### By age

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| 0-2y | 37 | 23.8% | 13.5% | 35.1% | 78.4% | 0.987 |
| 11y+ | 50 | 33.6% | 34.5% | 40.0% | 38.0% | 0.805 |
| 3-4y | 100 | 22.1% | 12.4% | 43.0% | 83.0% | 0.957 |
| 5-7y | 124 | 25.1% | 12.3% | 36.3% | 79.0% | 1.046 |
| 8-10y | 74 | 20.7% | 13.8% | 50.0% | 75.7% | 1.008 |

### By brand tier

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| average | 66 | 28.6% | 14.3% | 21.2% | 72.7% | 1.077 |
| excellent | 120 | 20.4% | 16.3% | 60.8% | 75.0% | 0.964 |
| good | 171 | 24.0% | 16.3% | 40.4% | 70.8% | 0.963 |
| poor | 28 | 34.7% | 11.4% | 7.1% | 92.9% | 1.069 |

### By price match

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| approx price | 84 | 27.6% | 19.7% | 27.4% | 60.7% | 0.993 |
| exact trim | 301 | 23.6% | 14.5% | 44.9% | 77.7% | 0.986 |

### By model

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| honda amaze | 2 | 28.9% | 8.2% | 0.0% | 100.0% | 1.047 |
| honda city | 28 | 20.5% | 27.3% | 67.9% | 42.9% | 0.81 |
| hyundai aura | 1 | 20.6% | 7.6% | 0.0% | 100.0% | 0.93 |
| hyundai creta | 24 | 16.2% | 14.0% | 66.7% | 75.0% | 0.971 |
| hyundai grand i10 nios | 6 | 34.1% | 12.1% | 0.0% | 83.3% | 1.112 |
| hyundai i20 | 24 | 25.7% | 16.9% | 37.5% | 62.5% | 0.968 |
| hyundai venue | 29 | 23.0% | 13.6% | 41.4% | 75.9% | 0.971 |
| jeep compass | 24 | 34.7% | 11.8% | 8.3% | 91.7% | 1.069 |
| kia seltos | 24 | 27.9% | 10.5% | 16.7% | 91.7% | 1.052 |
| kia sonet | 4 | 42.3% | 24.5% | 0.0% | 25.0% | 1.347 |
| mahindra scorpio n | 1 | 35.1% | 9.7% | 0.0% | 100.0% | 1.108 |
| mahindra xuv 3xo | 1 | 28.4% | 3.0% | 0.0% | 100.0% | 1.031 |
| mahindra xuv700 | 12 | 36.8% | 8.4% | 0.0% | 91.7% | 1.045 |
| maruti baleno | 25 | 16.1% | 7.3% | 68.0% | 100.0% | 0.988 |
| maruti brezza | 6 | 15.9% | 8.3% | 66.7% | 83.3% | 0.954 |
| maruti dzire | 15 | 12.4% | 11.3% | 73.3% | 73.3% | 0.961 |
| maruti grand vitara | 1 | 15.9% | 6.4% | 100.0% | 100.0% | 0.94 |
| maruti swift | 23 | 16.4% | 10.5% | 56.5% | 82.6% | 1.013 |
| maruti wagon r | 13 | 13.0% | 10.1% | 84.6% | 92.3% | 0.954 |
| mg hector | 19 | 17.3% | 9.6% | 52.6% | 89.5% | 0.952 |
| renault kiger | 4 | 34.8% | 16.3% | 0.0% | 50.0% | 1.219 |
| renault kwid | 15 | 38.6% | 23.2% | 0.0% | 40.0% | 1.315 |
| skoda slavia | 2 | 34.1% | 12.4% | 0.0% | 100.0% | 1.032 |
| tata altroz | 13 | 23.2% | 12.7% | 38.5% | 76.9% | 0.962 |
| tata harrier | 1 | 14.6% | 59.3% | 100.0% | 0.0% | 0.628 |
| tata nexon | 19 | 24.5% | 19.4% | 31.6% | 68.4% | 0.947 |
| tata punch | 4 | 29.4% | 9.0% | 25.0% | 100.0% | 1.069 |
| tata safari | 1 | 23.4% | 3.7% | 0.0% | 100.0% | 0.964 |
| tata tiago | 5 | 29.8% | 9.4% | 0.0% | 100.0% | 1.112 |
| toyota fortuner | 29 | 36.9% | 38.0% | 34.5% | 31.0% | 0.786 |
| toyota glanza | 1 | 3.6% | 19.6% | 100.0% | 100.0% | 0.836 |
| toyota innova crysta | 6 | 18.4% | 7.9% | 66.7% | 100.0% | 1.054 |
| toyota urban cruiser hyryder | 1 | 18.0% | 3.7% | 100.0% | 100.0% | 0.964 |
| volkswagen taigun | 1 | 34.4% | 1.9% | 0.0% | 100.0% | 1.02 |
| volkswagen virtus | 1 | 35.9% | 7.3% | 0.0% | 100.0% | 1.078 |

## Caveats

- Asking prices are dealer retail. An owner selling gets less; the app subtracts an adjustable dealer spread (default 12%), which these listings cannot measure.
- New prices are today's, so this measures value in today's rupees. A car bought years ago cost less in rupees then (inflation), and small cars got cheaper after the Sept 2025 GST cut.
- Where a trim is no longer sold (e.g. Hyundai's SX → HX rename), the new price is the middle of the range for that fuel and gearbox ("approx price" above).
- Running costs (fuel, insurance, servicing) cannot be backtested from listings.
- One snapshot in time; used-car prices move with the market.
