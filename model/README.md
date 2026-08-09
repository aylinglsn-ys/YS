# T2 Campaign — Daily Order Estimation (Model 4)

Produces `T2_Campaign_Model_4.xlsx` from `T2_Campaign_Model_3.xlsx` by filling
`Input!U` (Hist. T2 Daily Orders) and `Input!V` (Campaign Daily Order Est.) for all
29,166 rows, and adding the `MODEL_OrderEst` documentation sheet.

## Method

    Daily Order Est. = A(vendor) x Index^-1.20 x DiscountDepth%^+1.10 x UsageLimitFactor x L3M daily orders

* **Index** = MOV / L3M AOV, clipped to the observed support [0.19 ; 3.10].
* **DiscountDepth%** = coupon amount / MOV.
* **UsageLimitFactor** = 1.00 for usage limit 3, 0.70 for usage limit 1.
* **A(vendor)**
  * TOP30 by L3M GMV: own coefficient from that brand's Jan–Jul 2026 T2 history,
    shrunk toward its 3 nearest peers (log daily orders, log AOV) with weight
    `O / (O + 20,000)` campaign orders.
  * All other vendors: VMM 2.0 segment rate x `(L3M AOV / 450)^-1.48`.

Elasticities come from a within-brand fixed-effect regression on the voucher-level
history; segment rates are calibrated so the model reproduces the actual total
couponed-order volume of the Jan–Jul campaigns.

## Files

| File | Purpose |
|---|---|
| `model.py` | Parameters, coefficient fitting, row-level estimation |
| `build_xlsx.py` | XML-level patching of the Model 3 workbook + `MODEL_OrderEst` sheet |

Both scripts read intermediate pickles built from the source workbook
(`ent.pkl`, `long.pkl`, `inputmap2.pkl`) — see `MODEL_OrderEst` in the workbook for
the full parameter, segment and validation tables.
