# Data source and version receipt

## Official source

The authoritative source is USPTO PatentsView / USPTO Open Data Portal bulk data. The USPTO describes PatentsView as providing granted-patent data and disambiguated inventor/assignee entities, with the data pipeline sourced from USPTO records and updated on a recurring release cycle.

- PatentsView data landing page: https://www.uspto.gov/ip-policy/economic-research/patentsview-data
- PatentsView overview: https://www.uspto.gov/ip-policy/economic-research/patentsview
- PatentsView methodology: https://www.uspto.gov/ip-policy/economic-research/patentsview/methodology
- USPTO ODP bulk API product documentation: https://data.uspto.gov/apis/bulk-data/product
- ODP API product endpoint used for the current product check: https://api.uspto.gov/api/v1/datasets/products/pvgpatdis

## Local snapshot inspected

The pre-existing snapshot is read-only for this benchmark:

`C:\NTUST_PAPER\data\patentsview_20261120\`

The inventory script records headers, compressed bytes, row counts, year coverage, and SHA256 receipts without changing these files. It contains grant, assignee, CPC, abstract, and citation tables. No inventor-disambiguated archive was found in the local data tree at the time of the first run. The missing inventor layer is therefore marked `PENDING_OFFICIAL_DOWNLOAD`, not imputed from another table.

## Source identity rules

1. Every archive actually used receives compressed-file byte count, modification time, SHA256, local path, and declared source URL.
2. A failed current ODP request is retained as a receipt; credentials are never written to the repository or logs.
3. A legacy URL returning 403 is not treated as evidence that the data do not exist.
4. Any non-official mirror is ineligible for the primary result unless the source release and hash can be traced back to USPTO and the substitution is explicitly approved.

## Known limitation at freeze

The local grant snapshot has no 2026 rows, so 2026 is reported as `not_present_in_snapshot`, not as zero patents in the real world. Current ODP access may require an API key. The benchmark can still freeze protocol, validate all formula code on synthetic graphs, inventory the ten complete years, and run layers whose official source archives are already present.

