# Resale backtest — 2026-12-17

**Data:** 1127 real listings (Spinny API + Cars24 model pages, fetched 2026-12-17), each matched to today's ex-showroom price of the closest variant on CarWale. Dropped: {'model not priced new today': 505, 'no variant with that fuel on sale today': 63}.

**Question asked of the model:** a car that costs X new today — what is it worth after N years and K km? Compared with the real asking price (dealer retail, today's rupees).

**Method:** stable 70/30 split by listing id. Calibration (an age curve, brand-tier and per-model factors) is fitted on 649 training listings with an exact trim match; every number below is on the 307 held-out listings.

## Headline (held-out)

| | before | after |
|---|---:|---:|
| MAPE | 23.0% | 14.5% |
| median abs. error | 22.6% | 11.7% |
| within ±10% | 21.2% | 41.7% |
| within ±20% | 43.3% | 75.6% |
| median bias (model − actual) | -21.1% | 0.8% |
| actual / model, p10 – p90 | 0.951 – 1.651 | 0.806 – 1.275 |

The app's resale range now uses the held-out p10–p90 band: **×0.806 to ×1.275**.

## Cross-source check (fit on one site, test on the other)

| | n | MAPE | within ±20% | median actual/model |
|---|---:|---:|---:|---:|
| fit spinny, test cars24 | 607 | 20.5% | 62.4% | 0.911 |
| fit cars24, test spinny | 520 | 15.1% | 67.3% | 1.134 |

## Fitted calibration

Age factors (multiply the old model): 1y ×1.1265 (n=20), 2y ×1.2093 (n=49), 3y ×1.2768 (n=91), 4y ×1.293 (n=110), 5y ×1.2606 (n=57), 6y ×1.202 (n=40), 7y ×1.1614 (n=46), 8y ×1.1342 (n=41), 9y ×1.1015 (n=50), 10y ×1.0657 (n=40), 12y ×1.0829 (n=69), 14y ×1.1205 (n=29)

Brand-tier factors: average ×1.0793 (n=75), excellent ×1.0048 (n=285), good ×1.0934 (n=270), poor ×1.0516 (n=19)

Model factors (on top of the tier; shrunk toward 1): honda city ×0.8876 (n=22), hyundai creta ×0.871 (n=52), hyundai i20 ×1.0977 (n=59), kia seltos ×1.0151 (n=58), mahindra xuv700 ×1.085 (n=31), maruti baleno ×1.0027 (n=63), maruti brezza ×1.0084 (n=33), maruti dzire ×0.9818 (n=55), maruti swift ×0.9794 (n=51), maruti wagon r ×1.0359 (n=41), tata nexon ×1.0372 (n=61)

## Breakdowns (held-out)

### By site

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| cars24 | 169 | 19.8% | 15.8% | 55.6% | 75.1% | 0.94 |
| spinny | 138 | 26.9% | 12.8% | 28.3% | 76.1% | 1.056 |

### By age

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| 0-2y | 31 | 23.6% | 14.1% | 38.7% | 74.2% | 0.965 |
| 11y+ | 32 | 23.4% | 26.3% | 56.2% | 59.4% | 0.855 |
| 3-4y | 87 | 23.2% | 12.0% | 40.2% | 83.9% | 0.963 |
| 5-7y | 99 | 25.5% | 12.9% | 34.3% | 75.8% | 1.06 |
| 8-10y | 58 | 18.1% | 14.4% | 58.6% | 72.4% | 0.985 |

### By brand tier

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| average | 47 | 33.1% | 16.0% | 8.5% | 66.0% | 1.152 |
| excellent | 90 | 15.2% | 9.9% | 68.9% | 90.0% | 0.98 |
| good | 166 | 24.1% | 16.5% | 40.4% | 70.5% | 0.963 |
| poor | 4 | 34.6% | 12.6% | 0.0% | 75.0% | 1.162 |

### By price match

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| approx price | 74 | 28.7% | 19.2% | 24.3% | 59.5% | 1.005 |
| exact trim | 233 | 21.2% | 12.9% | 49.4% | 80.7% | 0.987 |

### By model

| group | n | MAPE before | MAPE after | within ±20% before | after | median actual/model after |
|---|---:|---:|---:|---:|---:|---:|
| honda amaze | 2 | 28.9% | 8.3% | 0.0% | 100.0% | 1.047 |
| honda city | 27 | 21.0% | 28.5% | 66.7% | 44.4% | 0.823 |
| hyundai aura | 1 | 20.6% | 7.7% | 0.0% | 100.0% | 0.929 |
| hyundai creta | 24 | 16.2% | 13.9% | 66.7% | 79.2% | 0.977 |
| hyundai grand i10 nios | 6 | 34.1% | 12.8% | 0.0% | 66.7% | 1.126 |
| hyundai i20 | 24 | 25.7% | 17.0% | 37.5% | 66.7% | 0.972 |
| hyundai venue | 29 | 23.0% | 13.5% | 41.4% | 75.9% | 0.967 |
| kia seltos | 24 | 27.9% | 10.8% | 16.7% | 91.7% | 1.039 |
| kia sonet | 4 | 42.3% | 23.2% | 0.0% | 25.0% | 1.331 |
| mahindra scorpio n | 1 | 43.0% | 20.4% | 0.0% | 0.0% | 1.256 |
| mahindra xuv 3xo | 1 | 28.4% | 2.9% | 0.0% | 100.0% | 1.03 |
| mahindra xuv700 | 10 | 38.0% | 9.7% | 0.0% | 90.0% | 1.056 |
| maruti baleno | 25 | 16.1% | 7.6% | 68.0% | 96.0% | 0.984 |
| maruti brezza | 6 | 15.9% | 9.0% | 66.7% | 100.0% | 0.942 |
| maruti dzire | 15 | 12.4% | 11.8% | 73.3% | 80.0% | 0.98 |
| maruti grand vitara | 1 | 15.9% | 8.5% | 100.0% | 100.0% | 0.922 |
| maruti swift | 23 | 16.4% | 10.9% | 56.5% | 87.0% | 1.005 |
| maruti wagon r | 13 | 13.0% | 10.2% | 84.6% | 92.3% | 0.942 |
| renault kiger | 4 | 34.8% | 15.6% | 0.0% | 50.0% | 1.193 |
| renault kwid | 15 | 38.6% | 22.6% | 0.0% | 40.0% | 1.321 |
| skoda slavia | 2 | 34.1% | 11.2% | 0.0% | 50.0% | 1.142 |
| tata altroz | 13 | 23.2% | 12.9% | 38.5% | 76.9% | 0.961 |
| tata nexon | 19 | 24.5% | 19.1% | 31.6% | 68.4% | 0.948 |
| tata punch | 4 | 29.4% | 9.1% | 25.0% | 100.0% | 1.069 |
| tata tiago | 5 | 29.8% | 10.5% | 0.0% | 80.0% | 1.106 |
| toyota glanza | 1 | 3.6% | 21.3% | 100.0% | 0.0% | 0.825 |
| toyota innova crysta | 5 | 20.2% | 9.7% | 60.0% | 100.0% | 1.06 |
| toyota urban cruiser hyryder | 1 | 18.0% | 5.8% | 100.0% | 100.0% | 0.945 |
| volkswagen taigun | 1 | 34.4% | 11.4% | 0.0% | 100.0% | 1.128 |
| volkswagen virtus | 1 | 35.9% | 16.4% | 0.0% | 100.0% | 1.196 |

## Caveats

- Asking prices are dealer retail. An owner selling gets less; the app subtracts an adjustable dealer spread (default 12%), which these listings cannot measure.
- New prices are today's, so this measures value in today's rupees. A car bought years ago cost less in rupees then (inflation), and small cars got cheaper after the Sept 2025 GST cut.
- Where a trim is no longer sold (e.g. Hyundai's SX → HX rename), the new price is the middle of the range for that fuel and gearbox ("approx price" above).
- Running costs (fuel, insurance, servicing) cannot be backtested from listings.
- One snapshot in time; used-car prices move with the market.
