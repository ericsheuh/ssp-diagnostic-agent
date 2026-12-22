# Accuracy results

Prompt: Streamlit app system prompt | Model: `claude-sonnet-5-5` | Publishers tested: 15 | Run: 2026-12-22 11:45

- **Overall: 15/15 correct**
- Planted problems diagnosed correctly: 10/10
- Clean publishers with no false alarm: 5/5
- Avg tool calls per diagnosis: 7.9
- Tokens: 412,403 in / 17,693 out
- Answers whose table marker built a real table: 14/15

| Publisher | Planted cause | Predicted | Result | Tool calls |
|---|---|---|---|---|
| P01 Riverton Ledger | traffic_drop | traffic_drop | Pass | 9 |
| P02 Summit Trail Weekly | ads_txt_line_removed | ads_txt_missing | Pass | 7 |
| P03 Kitchen Table Daily | floor_raised | floor_raised | Pass | 12 |
| P04 Gridiron Pulse | qps_throttle | qps_throttle | Pass | 8 |
| P05 Harbor Home & Garden | deal_expired | deal_ended | Pass | 8 |
| P06 Pixel Patch Gaming | seasonality | seasonality | Pass | 7 |
| P07 Metro Money Brief | buyer_block | buyer_block | Pass | 8 |
| P08 Coastline Travel Co | compound_traffic_drop_and_floor_raised | traffic_drop, floor_raised | Pass | 10 |
| P09 Northside Parenting | sellers_json_mismatch | sellers_json_mismatch | Pass | 7 |
| P10 Velocity Auto Review | ads_txt_wrong_account_id | ads_txt_wrong_account_id | Pass | 7 |
| P11 Lakeshore Recipes Hub | reseller_only_no_issue | seasonality | Pass | 7 |
| P12 Brightside Tech Notes | healthy | seasonality | Pass | 7 |
| P13 Evergreen Health Wire | healthy | seasonality | Pass | 7 |
| P14 Courtside Hoops | healthy | seasonality | Pass | 7 |
| P15 Starlight Style | healthy | seasonality | Pass | 7 |
