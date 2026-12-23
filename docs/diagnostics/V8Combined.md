# Nomolint diagnostic report

**Passed**

This report describes a formal model. Source mappings identify code associated with model actions. Establishing a violation in the application requires runtime evidence.

## Check

- Module `GeneratedCombined`
- Model file `GeneratedCombined.tla`
- Configuration file `V8Combined.cfg`
- Source map file `GeneratedCombined.map.json`
- Specification `Spec`
- TLC `TLC2 Version 2026.12.16.022133 (rev: 7c00e6c)`
- Exit code `0`
- Generated states `236`
- Distinct states `220`
- States left on queue `0`
- Exhaustive `yes`
- Wall time (seconds) `9.468`
- TLC elapsed `09s`
- Configured invariants `TypeOK`, `Check_PaymentConsistency`, `Check_InventoryConsistency`, `Check_NoDoubleCharge`, `Check_NonNegativeStock`, `Check_CompensationConsistency`, `Check_NoDoubleRefund`, `Check_NonNegativeBalance`, `Check_StockConservation`, `Check_BalanceConservation`, `Check_EffectIdentity`, `Check_RefundLink`

### Model parameters

- `initialStock` = `10`
- `initialBalance` = `10000`
- `rejectConfirmation` = `FALSE`
- `idempotentCharge` = `TRUE`
- `assumeTimeoutFailed` = `FALSE`
- `refundOnRejection` = `TRUE`
- `atomicCreation` = `TRUE`
- `claimOnce` = `FALSE`

### Fault rules

- `F1` with budget 2 at `ReserveFirst`, `ChargeFirst`
- `F2` with budget 1 at `CommitCharge`
- `F3` with budget 1 at `AfterCreation`
