-- Retain the existing eight decimal places; low-price markets can exceed 10^12 units/hour.
-- Cache writes are isolated separately: increasing capacity does not isolate other DB failures.
ALTER TABLE market_data_cache ALTER COLUMN volume TYPE NUMERIC(38,8);
