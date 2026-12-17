"""Read-only source audit; all writes are constrained to this directory."""
import concurrent.futures, csv, hashlib, io, json, os, re, subprocess, urllib.request, urllib.error, zipfile
from pathlib import Path
from datetime import datetime, timezone

OUT = Path(__file__).resolve().parent
BASE = OUT.parents[1]
ROOTS = [Path(x) for x in [r'C:\NTUST_PAPER', r'D:\Desk', r'C:\Users\user\Downloads', r'C:\Users\user\Documents', r'C:\Users\user\Desktop']]
def now(): return datetime.now(timezone.utc).isoformat()
def save(name, value):
    p = OUT / name
    assert p.resolve().parent == OUT
    p.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding='utf-8')
def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(8*1024*1024), b''): h.update(b)
    return h.hexdigest()

def census():
    roots, paths = [], []
    for root in ROOTS:
        if not root.exists():
            roots.append({'root':str(root),'exists':False}); continue
        p = subprocess.run(['rg','--files','--hidden','--no-ignore','-g','!.git','-g','!node_modules',str(root)], capture_output=True, encoding='utf-8', errors='replace')
        found = p.stdout.splitlines()
        roots.append({'root':str(root),'exists':True,'listed_files':len(found),'rg_exit_code':p.returncode,'error_line_count':len(p.stderr.splitlines()),'error_examples':p.stderr.splitlines()[:10]})
        paths.extend(found)
        print('CENSUS', root, len(found), flush=True)
    paths = sorted(set(paths))
    named = [p for p in paths if re.search(r'inventor(?!y)|persistent_invent',Path(p).name,re.I)]
    extensions = ('.zip','.7z','.rar','.tar','.tgz','.tar.gz','.tar.zst','.gz')
    containers = [p for p in paths if p.lower().endswith(extensions)]
    # Central directories only: all ZIP containers in the requested roots, including generically named backups.
    zip_checks, matches, unsupported = [], [], []
    for p in containers:
        if OUT in Path(p).parents: continue
        if not p.lower().endswith('.zip'):
            unsupported.append(p); continue
        try:
            with zipfile.ZipFile(p) as z:
                members = [i for i in z.infolist() if re.search(r'inventor(?!y)|persistent_invent',i.filename,re.I)]
                hits = [{'member':i.filename,'bytes':i.file_size,'compressed_bytes':i.compress_size,'crc32':f'{i.CRC:08x}'} for i in members]
                zip_checks.append({'path':p,'members':len(z.infolist()),'inventor_matches':hits})
                if hits: matches.append({'path':p,'matches':hits})
        except Exception as e:
            zip_checks.append({'path':p,'error_type':type(e).__name__})
    old_evidence = [p for p in paths if re.search(r'patent|brokerage|structural.hole',p,re.I) and re.search(r'(manifest|source|download|receipt|inventory|readme)',Path(p).name,re.I) and Path(p).suffix.lower() in ['.md','.json','.txt','.py','.csv'] and OUT not in Path(p).parents]
    references=[]
    pattern=re.compile(r'g_inventor|inventor_disambiguated|pvgpatdis|data\.patentsview\.org|release.version|release.date|2025.?12.?31',re.I)
    for p in old_evidence:
        try:
            if Path(p).stat().st_size > 5_000_000: continue
            text=Path(p).read_text(encoding='utf-8-sig',errors='replace')
            hits=[n for n,line in enumerate(text.splitlines(),1) if pattern.search(line)]
            if hits: references.append({'path':p,'matching_line_numbers':hits[:100],'sha256':sha(p)})
        except OSError: pass
    # Presence only. No environment values, credential values, cookies or signed URL queries are retained.
    key_names=['USPTO_API_KEY','ODP_API_KEY','PATENTSVIEW_API_KEY','USPTO_ODP_API_KEY']
    keys={'process_environment':{k:bool(os.environ.get(k)) for k in key_names}, 'dotenv_presence':[], 'values_recorded':False,'keys_used_for_network':False}
    for p in paths:
        if Path(p).name not in ['.env','.env.local'] or not re.search(r'NTUST_PAPER|patent|structural.hole',p,re.I): continue
        try:
            if Path(p).stat().st_size>100_000: continue
            t=Path(p).read_text(encoding='utf-8-sig',errors='replace')
            found={k:bool(re.search(r'^\s*(?:export\s+)?'+re.escape(k)+r'\s*=\s*\S',t,re.M)) for k in key_names}
            keys['dotenv_presence'].append({'path':p,'key_assignment_present':found})
        except OSError: pass
    relevant_other=[p for p in unsupported if re.search(r'patent|inventor(?!y)|brokerage|structural.hole',p,re.I)]
    other_by_suffix={s:sum(p.lower().endswith(s) for p in unsupported) for s in ['.gz','.7z','.rar','.tar','.tgz','.zst']}
    result={'generated_utc':now(),'roots':roots,'method':'rg --files --hidden --no-ignore; exclude .git and node_modules; no disk-wide scan','named_inventor_candidates':named,'archive_counts':{'total':len(containers),'zip_inspected':len(zip_checks),'zip_errors':sum('error_type' in x for x in zip_checks),'other_formats_uninspected':len(unsupported)},'zip_inventor_matches':matches,'zip_checks':zip_checks,'other_archive_formats_uninspected_counts':other_by_suffix,'other_archive_formats_uninspected_relevant_paths':relevant_other,'other_archive_formats_path_list_sha256':hashlib.sha256('\n'.join(unsupported).encode()).hexdigest(),'old_evidence_candidates':len(old_evidence),'old_evidence_references':references,'key_presence':keys,'limitations':['Nested archives are not recursively unpacked.','Non-ZIP archives are counted; patent-related paths are retained. Contents not inspected by this phase.','Search excludes .git and node_modules; inaccessible paths are reported.']}
    save('local_search_receipt.json',result)
    print('CENSUS_DONE',json.dumps({'named_candidates':named,'archives':result['archive_counts'],'zip_inventor_matches':matches,'old_references':len(references)}),flush=True)
    return result

def inventory():
    previous=json.loads((BASE/'work/source_manifest.json').read_text(encoding='utf-8-sig'))
    snap=Path(r'C:\NTUST_PAPER\data\patentsview_20261120')
    old={r['name']:r for r in previous['records']}
    records=[]
    for p in sorted(snap.glob('*.zip')):
        before=p.stat(); digest=sha(p)
        with zipfile.ZipFile(p) as z:
            members=[]
            for m in z.infolist():
                if m.is_dir(): continue
                with z.open(m) as raw:
                    header=next(csv.reader(io.TextIOWrapper(raw,encoding='utf-8-sig'),delimiter='\t'))
                members.append({'name':m.filename,'bytes_uncompressed':m.file_size,'bytes_compressed':m.compress_size,'crc32':f'{m.CRC:08x}','zip_timestamp':list(m.date_time),'header':header})
        after=p.stat()
        prior=old.get(p.name)
        records.append({'name':p.name,'local_path':str(p),'exists':True,'bytes':before.st_size,'modified_utc':datetime.fromtimestamp(before.st_mtime,timezone.utc).isoformat(),'sha256':digest,'stable_during_check':before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns,'previous_sha256':prior.get('sha256') if prior else None,'matches_previous_sha256':digest==prior['sha256'] if prior and prior.get('sha256') else None,'declared_source_url':prior.get('source_url') if prior else None,'source_url_evidence':'Prior local manifest declaration; not an authenticated download receipt.' if prior else 'No source URL receipt inspected for this archive.','release_version':None,'release_version_status':'UNVERIFIED','official_provenance_status':'UNVERIFIED','official_published_checksum':None,'zip_members':members,'validation_scope':'Full compressed SHA256; ZIP directory and first TSV header only, not full decompression/CRC or row-level QA.'})
        print('HASHED',p.name,flush=True)
    save('archive_inventory.json',{'generated_utc':now(),'previous_manifest_path':str(BASE/'work/source_manifest.json'),'previous_manifest_sha256':sha(BASE/'work/source_manifest.json'),'records':records})
    return records

HEADERS=['Content-Type','Content-Length','Content-Range','Accept-Ranges','Last-Modified','ETag','Date','Server','x-amz-version-id']
def probe(url,method):
    req=urllib.request.Request(url,method=method,headers={'User-Agent':'DataProvenanceAudit/1.0','Accept-Encoding':'identity',**({'Range':'bytes=0-4095'} if method=='GET' else {})})
    rec={'checked_utc':now(),'url':url,'method':method,'range':'bytes=0-4095' if method=='GET' else None,'authentication':'none'}
    try:
        try: response=urllib.request.urlopen(req,timeout=25)
        except urllib.error.HTTPError as e: response=e
        with response as r:
            rec.update({'http_status':r.status,'final_url_without_query':r.url.split('?')[0],'headers':{k:r.headers[k] for k in HEADERS if k in r.headers}})
            body=r.read(4096) if method=='GET' else b''
            rec.update({'body_bytes_read':len(body),'body_sha256':hashlib.sha256(body).hexdigest() if body else None,'zip_magic':body[:4].hex() if body else None,'zip_signature_present':body.startswith(b'PK\x03\x04') if body else False})
            if method=='GET' and 'json' in r.headers.get('Content-Type',''):
                try:
                    j=json.loads(body)
                    rec['json_top_level_keys']=list(j.keys()) if isinstance(j,dict) else None
                except (ValueError,UnicodeError): pass
    except Exception as e: rec['network_error_type']=type(e).__name__
    return rec

def network():
    urls=['https://api.uspto.gov/api/v1/datasets/products/pvgpatdis','https://s3.amazonaws.com/data.patentsview.org/download/g_inventor_disambiguated.tsv.zip','https://data.patentsview.org/download/g_inventor_disambiguated.tsv.zip']
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        checks=list(ex.map(lambda x:probe(*x),[(u,m) for u in urls for m in ['HEAD','GET']]))
    save('official_http_receipt.json',{'generated_utc':now(),'checks':checks,'max_body_bytes_per_GET':4096,'full_bulk_download_attempted':False,'note':'403 means request denied, not proof of object absence. HEAD success or an HTML 200 is not archive access.'})
    print('HTTP_DONE',json.dumps(checks),flush=True)
    return checks

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futures=[ex.submit(f) for f in [census,inventory,network]]
        for f in futures: f.result()
