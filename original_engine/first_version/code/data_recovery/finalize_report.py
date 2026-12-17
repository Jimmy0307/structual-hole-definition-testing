"""Assemble reviewable provenance report from retained checks."""
import json
from pathlib import Path
import collect_evidence as c

def read(name): return json.loads((c.OUT/name).read_text(encoding='utf-8'))
local=read('local_search_receipt.json')
inventory=read('archive_inventory.json')
http=read('official_http_receipt.json')
metadata=read('official_metadata_receipt.json')
schema=read('inventor_expected_schema.json')
fields=[x['values'][0] for x in schema['rows'] if 171<=x['row']<=177]
extra=[c.BASE/'02_DATA_SOURCE_AND_VERSION.md',c.BASE/'work/source_manifest.json',c.BASE/'work/patent_inventory.json',Path(r'C:\NTUST_PAPER\research\category_fusion_identifiability\patent_track_20261120\manifests\SOURCE_MANIFEST.json'),Path(r'C:\NTUST_PAPER\research\category_fusion_identifiability\patent_track_20261120\01_SOURCE_INVENTORY.md')]
old=[{'path':str(p),'sha256':c.sha(p),'evidence_type':'local declaration or prior inventory, not official checksum'} for p in extra]
source_urls={
 'current_official_landing':'https://www.uspto.gov/ip-policy/economic-research/patentsview/data',
 'official_product_landing':'https://data.uspto.gov/bulkdata/datasets/pvgpatdis',
 'official_q4_2025_announcement':'https://www.uspto.gov/subscription-center/2026/patentsview-releases-q4-2025-data-update',
 'official_legacy_url_configuration':'https://github.com/PatentsView/PatentsView-Code-Examples/blob/main/data-downloads/sources.yml',
 'official_dictionary':'https://www.uspto.gov/sites/default/files/documents/data-dictionary-PVGPATDIS.xlsx'}
missing={'name':'g_inventor_disambiguated.tsv.zip','local_path':str(Path(r'C:\NTUST_PAPER\data\patentsview_20261120')/'g_inventor_disambiguated.tsv.zip'),'exists':False,'sha256':None,'bytes':None,'release_version':None,'release_version_status':'UNVERIFIED','official_provenance_status':'UNVERIFIED','recovery_status':'NOT_RECOVERED_OFFICIAL_ACCESS_UNAVAILABLE','local_schema':None,'expected_schema':fields,'expected_schema_source':source_urls['official_dictionary'],'expected_schema_is_observed_local_schema':False,'expected_incidence_keys':['patent_id','inventor_id'],'expected_mention_key':['patent_id','inventor_sequence'],'key_uniqueness_test':'NOT_RUN_MISSING_FILE','local_candidates_accepted':0,'downloaded_bulk_files':0}
receipts=['local_search_receipt.json','archive_inventory.json','official_http_receipt.json','official_metadata_receipt.json','inventor_expected_schema.json','nonzip_relevant_header_checks.json']
manifest={
 'manifest_version':'SHMB-DATA-RECOVERY-20261203-v1','generated_utc':c.now(),'timezone':'Asia/Taipei','write_scope':str(c.OUT),
 'status':{'recovery':'NOT_RECOVERED','local_integrity':'PASS_FOR_FIVE_PREVIOUSLY_HASHED_FILES','provenance':'UNVERIFIED','release_version':'UNVERIFIED','official_checksum_matches':0},
 'source_snapshot_root':r'C:\NTUST_PAPER\data\patentsview_20261120',
 'release_version':None,'release_version_status':'UNVERIFIED','release_date':None,
 'release_interpretation':'Directory date 20261120 is a local snapshot label, not a verified USPTO release. Q4 2025 is a plausible coverage match, not an assigned release.',
 'files':inventory['records']+[missing],
 'counts':{'archives_locally_hashed':len(inventory['records']),'previous_hashes_checked':sum(x['matches_previous_sha256'] is not None for x in inventory['records']),'previous_hashes_matched':sum(x['matches_previous_sha256'] is True for x in inventory['records']),'official_provenance_verified':0,'missing_required_inventor_archives':1,'expected_inventor_columns':len(fields)},
 'local_search':{'roots':local['roots'],'listed_file_total':sum(x.get('listed_files',0) for x in local['roots']),'zip_archives_inspected':local['archive_counts']['zip_inspected'],'zip_errors':local['archive_counts']['zip_errors'],'accepted_inventor_bulk_candidates':0,'excluded_name_hits':local['named_inventor_candidates'],'excluded_zip_hits':local['zip_inventor_matches'],'limitations':local['limitations']+['Ten patent/structural-hole-related gzip headers separately inspected; generic non-ZIP containers and nested archives not comprehensively searched.']},
 'official_sources':source_urls,'http_checks':http['checks']+metadata['checks'],
 'key_presence_only':local['key_presence'],
 'official_dictionary_receipt':{k:v for k,v in metadata['dictionary_download'].items() if k!='inventor_rows'},
 'prior_local_evidence':old,
 'evidence_receipts':[{'path':str(c.OUT/n),'sha256':c.sha(c.OUT/n)} for n in receipts],
 'interpretation_guards':['A local SHA256 establishes content identity relative to another local file/receipt, not publisher authenticity.','Declared legacy URLs are not evidence of actual acquisition from those URLs.','403/401 responses establish denied unauthenticated access in this environment, not that inventor data do not exist.','An HTML landing-page 200 does not establish accessible bulk data.','ZIP timestamps, modification times, field compatibility and year coverage cannot identify an official release.','Official current dictionary validates expected schema only; it does not authenticate local archives.','No mirror substitution, identity imputation, benchmark execution or baseline modifications were performed.'],
 'next_required_evidence':['Authorized ODP product/file metadata with explicit release ID/date and exact inventor download URL.','Actual official inventor archive and its download receipt; SHA256 and complete ZIP/row/key checks before use.','Publisher checksum or preserved authenticated acquisition receipt linking each existing archive hash to a named official release.','Confirm all layer tables use a compatible release before analysis.']}
import csv
import pyarrow.parquet as pq
grant_receipt_path=c.BASE/'revision_20261203/data_index/GRANT_INDEX_RECEIPT.json'
grant_receipt=json.loads(grant_receipt_path.read_text(encoding='utf-8'))
grant_path=Path(grant_receipt['output'])
grant_sha=c.sha(grant_path)
assert grant_sha==grant_receipt['sha256']
parquet=pq.ParquetFile(grant_path)
partition_path=grant_receipt_path.parent/'GRANT_PARTITION_COUNTS.csv'
with partition_path.open(encoding='utf-8-sig',newline='') as f:
    partitions=list(csv.DictReader(f))
total=sum(int(r['rows']) for r in partitions)
primary=sum(int(r['rows']) for r in partitions if '2016'<=r['year']<='2025' and r['patent_type']=='utility' and r['withdrawn']=='0')
year2016=sum(int(r['rows']) for r in partitions if r['year']=='2016' and r['patent_type']=='utility' and r['withdrawn']=='0')
assert total==parquet.metadata.num_rows==grant_receipt['rows']
assert primary==grant_receipt['primary_nonwithdrawn_utility_2016_2025']
assert year2016==grant_receipt['year_2016']
grant_source=next(x for x in manifest['files'] if x['name']=='g_patent.tsv.zip')
assert str(Path(grant_receipt['source']))==grant_source['local_path']
assert c.sha(grant_source['local_path'])==grant_source['sha256']
grant_check={'checked_utc':c.now(),'status':'PASS_RECEIPT_HASH_METADATA_AND_PARTITION_CONSISTENCY','receipt_path':str(grant_receipt_path),'receipt_sha256':c.sha(grant_receipt_path),'index_path':str(grant_path),'index_bytes':grant_path.stat().st_size,'index_sha256':grant_sha,'source_path':grant_source['local_path'],'source_sha256_rechecked':grant_source['sha256'],'parquet_rows':parquet.metadata.num_rows,'parquet_schema':[{'name':f.name,'type':str(f.type)} for f in parquet.schema_arrow],'partition_counts_path':str(partition_path),'partition_counts_sha256':c.sha(partition_path),'partition_rows_sum':total,'primary_nonwithdrawn_utility_2016_2025':primary,'primary_2016':year2016,'producer_reported_unique_ids':grant_receipt['unique_ids'],'producer_reported_duplicate_ids':grant_receipt['duplicate_ids'],'uniqueness_independently_recomputed':False,'source_release':None,'release_version_status':'UNVERIFIED','official_provenance_status':'UNVERIFIED','scope':'Read-only metadata/hash and partition receipt check; no index rebuild or row-by-row source replay.'}
c.save('GRANT_INDEX_CHECK.json',grant_check)
manifest['grant_index_check']=grant_check
grant_source['grant_row_inventory']={k:grant_check[k] for k in ['parquet_rows','primary_nonwithdrawn_utility_2016_2025','primary_2016','producer_reported_unique_ids','producer_reported_duplicate_ids','uniqueness_independently_recomputed']}
grant_source['grant_row_inventory']['evidence_path']=str(c.OUT/'GRANT_INDEX_CHECK.json')
manifest['evidence_receipts'].append({'path':str(c.OUT/'GRANT_INDEX_CHECK.json'),'sha256':c.sha(c.OUT/'GRANT_INDEX_CHECK.json')})
c.save('DATA_SOURCE_MANIFEST.json',manifest)
root_rows='\n'.join(f"| `{x['root']}` | {x['listed_files']:,} | {x['rg_exit_code']} / {x['error_line_count']} |" for x in local['roots'])
hash_rows='\n'.join(f"| `{x['name']}` | {x['bytes']:,} | `{x['sha256']}` | {'match' if x['matches_previous_sha256'] else 'new local hash'} |" for x in inventory['records'])
http_rows='\n'.join(f"| `{x['url']}` | {x['method']} | {x.get('http_status',x.get('network_error_type'))} | {x.get('headers',{}).get('Content-Type','unavailable')} | {x.get('body_bytes_read',0)} |" for x in manifest['http_checks'])
schema_rows='\n'.join(f"| `{x['name']}` | {', '.join('`'+col+'`' for col in x['zip_members'][0]['header'])} |" for x in inventory['records'])
report=f'''# Inventor recovery and data provenance report — 2026-12-03

Checked UTC: {manifest['generated_utc']}. Local date: 2026-12-03 Asia/Taipei.

## Result and ownership

**Inventor recovery: NOT RECOVERED. Data provenance: UNVERIFIED. Release version: UNVERIFIED.** No official inventor bulk archive was accessible through the checked unauthenticated routes. The five previously hashed source archives still match their local receipts. Twelve existing archives were hashed and their actual TSV headers read. Zero archives are newly certified as an official release.

All new files are confined to `{c.OUT}`. Source ZIPs, frozen baseline files, main scripts and other agents' revision outputs were opened only for reading. No bulk data were downloaded or substituted. The only downloaded artifact is the 214,822-byte official schema workbook.

## Local inventor recovery check

Search: `rg --files --hidden --no-ignore`, excluding `.git` and `node_modules`, across the five user-specified roots. All roots exist. The second census listed **559,881 files**; these are file entries, not distinct content hashes. Concurrent work means these counts describe this census only.

| Root | Listed files | rg exit / error lines |
|---|---:|---:|
{root_rows}

Inspected **275 ZIP central directories**, with **0 ZIP-open errors**. No member matching a PatentsView inventor bulk table was found. The single inventor-named member was `manifest/winx64/inventor.xml` (573 uncompressed bytes) in the ANSYS installer archive in Downloads. It is software installation metadata, not patent records. Two `usfed_download_inventories.py` filename hits concern US federal AI inventories and are also excluded. No local candidate was accepted.

The broad compressed-file census contained 140,720 entries, mostly unrelated gzip files; it is not a count of patent datasets. Ten patent/structural-hole-related gzip headers were inspected separately and identify derived incidence/metric/oracle outputs, not raw inventor data. Non-ZIP containers and nested archives were **not exhaustively content-inspected**; therefore this result is “not found in the checked paths and ZIP directories,” not proof of absence from the machine. Full ZIP listing receipts and search exclusions are retained in `local_search_receipt.json`.

## Official access check

Each GET below requested bytes 0–4095 and consumed at most 4,096 bytes; HEAD consumed no body. No credentials were submitted. Only allowlisted response headers and body hashes were retained, with no cookies or credential values. The network error on `data.patentsview.org` is retained as `URLError`; its underlying DNS/TLS cause was not classified.

| Endpoint | Method | Result | Response type | Body bytes read |
|---|---|---|---|---:|
{http_rows}

ODP product metadata returned HEAD 403 and GET 401. Legacy S3 inventor returned HEAD/GET 403. These are access failures, not evidence that the objects do not exist. The ODP product and download documentation routes returned the same HTML shell, not a ZIP or product file list. No authoritative inventor file URL/version could be resolved from accessible product metadata, so no guessed download routes were used.

The [official data page]({source_urls['current_official_landing']}) directs downloads to ODP and states that a MyUSPTO login is needed. The [official Q4 2025 announcement]({source_urls['official_q4_2025_announcement']}) describes coverage through December 31, 2025. This explains an available official release; it does not establish the identity of local archives. The historical S3 URL pattern is documented in the [publisher's code examples]({source_urls['official_legacy_url_configuration']}).

## Existing hashes and official-release provenance check

Source root: `C:\\NTUST_PAPER\\data\\patentsview_20261120`.

| Archive | Compressed bytes | Recomputed SHA-256 | Previous local receipt |
|---|---:|---|---|
{hash_rows}

All five previously recorded SHA-256 values match; all twelve files were stable in size/mtime during their checks. Other seven hashes are new local receipts. This establishes local content identity and repeatability. **It does not establish official origin, an official release ID, or version compatibility between tables.** No publisher checksum was retrieved. The source URLs in the old manifest are declarations; the inspected main script constructs those URLs from fixed filenames. Such declarations are not acquisition receipts.

The old patent-track `manifests/SOURCE_MANIFEST.json` and `01_SOURCE_INVENTORY.md` describe a user download on 2026-11-20 and report coverage ending 2025-12-30. Those are local historical assertions, not publisher-signed release metadata. The existing baseline inventory's grant counts/date range were read as prior results, not recomputed here. ZIP member timestamps around February 2026 and the folder label `20261120` are packaging/local dates, not authoritative release identifiers. Q4 2025 is plausible but remains **UNVERIFIED**. The manifest explicitly leaves `release_version` and `release_date` null.

## Schema and source-key check

These are actual locally observed headers; no source rows were exported. The full inventory also records ZIP member sizes, CRC values and timestamps.

| Archive | Observed header |
|---|---|
{schema_rows}

The inventor file is missing, so **no local inventor schema, row count, key uniqueness or join completeness was observed**. The official [PVGPATDIS dictionary]({source_urls['official_dictionary']}) was downloaded successfully and retained as `official_data_dictionary_PVGPATDIS.xlsx`; SHA-256 `{metadata['dictionary_download']['sha256']}`. Sheet1 rows 171–177 define the expected fields:

`{', '.join(fields)}`.

The expected incidence keys are `patent_id` and `inventor_id`; the expected mention identifier combines `patent_id` and `inventor_sequence`. Sequence is zero-based in the current dictionary. These are schema expectations, not tested uniqueness claims. A recovered file must be checked against its own release dictionary before use; a current dictionary cannot authenticate earlier data.

## Credential source presence check

Only presence was recorded for process environment names `USPTO_API_KEY`, `ODP_API_KEY`, `PATENTSVIEW_API_KEY`, and `USPTO_ODP_API_KEY`: all **false**. No relevant `.env` or `.env.local` was found by the scoped census. This does not assert absence from Windows credential stores, browser sessions, other configuration names, user/machine environment scopes or files outside the search. No key guessing, secret output, credential-store access or authenticated request occurred.

## Required next evidence

Recover through an authorized ODP session that exposes the product release and exact inventor file URL. Save release ID/date, download time, file metadata and acquisition receipt together; then hash the inventor ZIP and validate complete archive integrity, schema, row keys and cohort joins before enabling the inventor layer. Obtain an official checksum or preserved acquisition evidence linking each existing archive to the release. Resolve cross-table release compatibility separately. Keep the current primary status `PENDING_OFFICIAL_DOWNLOAD`; do not impute inventors from assignees, substitute a non-official mirror, or promote local hash consistency to official provenance.

## Deliverables and limits

`DATA_SOURCE_MANIFEST.json` carries all twelve archive records plus an explicit missing inventor record, expected schema, null release identity, HTTP checks, source-presence flags and evidence hashes. Supporting receipts: `archive_inventory.json`, `local_search_receipt.json`, `official_http_receipt.json`, `official_metadata_receipt.json`, `inventor_expected_schema.json`, and `nonzip_relevant_header_checks.json`.

Validation covers full compressed-file SHA-256, readable ZIP metadata, first TSV headers, bounded HTTP responses and the downloaded official dictionary. Full source decompression/CRC, row-level validation and inventor analytics were not run. No claim of official-release verification or successful inventor recovery is made.
'''
grant_section=f'''## New grant-index receipt check

Read-only producer receipt: `{grant_receipt_path}`. Index: `{grant_path}`.

The index SHA-256 was independently recomputed as `{grant_sha}` and matches the receipt. Parquet metadata records **{total:,} rows**. The independently summed partition-count file also totals {total:,}; its non-withdrawn utility cohort for 2016–2025 is **{primary:,}**, including **{year2016:,}** for 2016. The source grant ZIP SHA-256 was rechecked and still matches the data-source record.

The producer reports {grant_receipt['unique_ids']:,} unique patent IDs and {grant_receipt['duplicate_ids']} duplicates. Uniqueness was **not independently recomputed** in this recovery audit. Observed Parquet fields are `patent_id`, `patent_type`, `patent_date`, `withdrawn`, `year`, `primary`, and `is_2016`; field types and receipt/partition hashes are retained in `GRANT_INDEX_CHECK.json`. The index is a local derived artifact, not evidence of publisher authenticity. Official source provenance and release identity remain **UNVERIFIED**. No grant index or source file was rewritten.

'''
report=report.replace('## Schema and source-key check',grant_section+'## Schema and source-key check')
(c.OUT/'DATA_RECOVERY_REPORT.md').write_text(report,encoding='utf-8')
print(json.dumps({'report':str(c.OUT/'DATA_RECOVERY_REPORT.md'),'manifest':str(c.OUT/'DATA_SOURCE_MANIFEST.json'),'status':manifest['status'],'counts':manifest['counts']}))
