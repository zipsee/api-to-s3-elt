-- Raw NYC 311 table over the date-partitioned JSONL the CLI writes.
--
-- Partition projection means Athena works out partitions from the template below, so
-- there's no MSCK REPAIR or Glue crawler after each load. A day with no files just
-- returns no rows.
--
-- `date` is a reserved word in Athena DDL, hence the backticks here. In SELECTs quote
-- it with double quotes: WHERE "date" = '2026-12-20'. With the date projection type the
-- partition column is a STRING in the yyyy-MM-dd format, so compare it as text.
--
-- Everything is STRING on purpose. Socrata sends numbers and timestamps as JSON strings
-- anyway, and casting belongs in the next layer, not in a table over raw files.
-- Replace nyc311-raw with your bucket (it's the CLI's default --bucket).

CREATE EXTERNAL TABLE IF NOT EXISTS nyc311_raw (
    unique_key              STRING,
    created_date            STRING,
    closed_date             STRING,
    agency                  STRING,
    agency_name             STRING,
    complaint_type          STRING,
    descriptor              STRING,
    location_type           STRING,
    incident_zip            STRING,
    incident_address        STRING,
    city                    STRING,
    borough                 STRING,
    status                  STRING,
    resolution_description  STRING,
    latitude                STRING,
    longitude               STRING
)
PARTITIONED BY (`date` STRING)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
WITH SERDEPROPERTIES ('ignore.malformed.json' = 'FALSE')
LOCATION 's3://nyc311-raw/raw/nyc311/'
TBLPROPERTIES (
    'projection.enabled'          = 'true',
    'projection.date.type'        = 'date',
    'projection.date.format'      = 'yyyy-MM-dd',
    'projection.date.range'       = '2020-01-01,NOW',
    'projection.date.interval'    = '1',
    'projection.date.interval.unit' = 'DAYS',
    'storage.location.template'   = 's3://nyc311-raw/raw/nyc311/date=${date}/'
);
