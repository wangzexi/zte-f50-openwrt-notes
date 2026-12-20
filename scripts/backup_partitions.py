#!/usr/bin/env python3
"""Export every ZTE F50 partition except userdata/RPMB through the UFI-TOOLS
panel (http://192.168.0.1:2333) root shell, with SHA-256 checks. Read-only for
partitions; uses temporary files on the device's userdata.

Env: F50_IFACE (host interface facing the F50, default en9),
     F50_UFI_PASSWORD (panel password, default admin). Needs Python 3.11+.
Output: ./stock-backup/B09-full-<timestamp>/
"""
import concurrent.futures
import datetime
import hashlib
import hmac
import json
import os
import pathlib
import re
import subprocess
import time

ROOT = '/data/data/com.minikano.f50_sms/files/uploads'
OUT = pathlib.Path('stock-backup') / datetime.datetime.now().strftime('B09-full-%Y%m%d-%H%M%S')
OUT.mkdir(mode=0o700, parents=True)
CHUNK = 128 * 1024 * 1024
RUN = 'f50-stock-' + str(time.time_ns())

def request(path, payload=None, output=None):
    stamp = str(time.time_ns() // 10**6)
    method = 'POST' if payload else 'GET'
    sha = hashlib.sha256
    token = hmac.digest(b'minikano_kOyXz0Ciz4V7wR0IeKmJFYFQ20jd', f'minikano{method}{path}{stamp}'.encode(), 'md5')
    signature = sha(sha(token[:8]).digest() + sha(token[8:]).digest()).hexdigest()
    args = ['curl', '--interface', os.environ.get('F50_IFACE', 'en9'), '--noproxy', '*', '-fsS', '--max-time', '120',
            '-H', f'kano-t: {stamp}', '-H', f'kano-sign: {signature}',
            '-H', 'authorization: ' + sha(os.environ.get('F50_UFI_PASSWORD', 'admin').encode()).hexdigest()]
    if payload:
        args += ['-H', 'Content-Type: application/json', '--data-binary', json.dumps(payload)]
    if output:
        args += ['-o', str(output)]
    return subprocess.check_output(args + ['http://192.168.0.1:2333' + path])

def shell(command):
    obj = json.loads(request('/api/root_shell', {'command': command, 'timeout': 95000}))
    if obj.get('error'):
        raise RuntimeError(str(obj['error'])[:250])
    result = obj['result']
    return result if isinstance(result, str) else result['content']

def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def export(name, source, size, offset=0, is_region=False):
    dest = OUT / (name + '.img')
    partial = dest.with_suffix('.img.partial')
    remote_name = f'{RUN}-{name}.img'
    remote = f'{ROOT}/{remote_name}'
    local_chunk = dest.with_suffix('.chunk')
    source_hasher = hashlib.sha256()
    try:
        with partial.open('wb') as saved:
            for position in range(0, size, CHUNK):
                length = min(CHUNK, size-position)
                start = offset + position
                if length % 4096 or start % 4096:
                    raise RuntimeError('unexpected alignment')
                command = (f'dd if={source} of={remote} bs=4096 skip={start//4096} count={length//4096} '
                           f'2>/dev/null && sha256sum {remote}')
                expected = re.findall(r'(?m)^([a-f0-9]{64})\s', shell(command))
                request('/api/uploads/' + remote_name, output=local_chunk)
                if len(expected) != 1 or local_chunk.stat().st_size != length or file_hash(local_chunk) != expected[0]:
                    raise RuntimeError('chunk size or digest mismatch')
                with local_chunk.open('rb') as stream:
                    while block := stream.read(1024*1024):
                        saved.write(block)
                        source_hasher.update(block)
                local_chunk.unlink()
                if size > CHUNK:
                    print(f'{name} {position+length}/{size}', flush=True)
        digest = source_hasher.hexdigest()
        if not is_region:
            expected = re.findall(r'(?m)^([a-f0-9]{64})\s', shell(f'sha256sum {source}'))
            if expected != [digest]:
                raise RuntimeError('source changed or full hash mismatched')
        partial.rename(dest)
        return {'name': name, 'bytes': size, 'sha256': digest}
    finally:
        local_chunk.unlink(missing_ok=True)
        try:
            shell('rm -f ' + remote)
        except Exception:
            pass

inventory = shell('getprop ro.build.display.id; getprop ro.boot.slot_suffix; cat /proc/partitions; ls -l /dev/block/by-name; cat /sys/class/block/mmcblk0/queue/logical_block_size /sys/class/block/mmcblk0/size; mkdir -p ' + ROOT)
if not inventory.splitlines()[:2] == ['F50_FLYMODEM_ZYV1.0.0B09','_a']:
    raise SystemExit('Unexpected firmware or slot; stopped.')
(OUT/'device-layout.txt').write_text(inventory + '\n')
sizes = {name: int(kib)*1024 for kib, name in re.findall(r'(?m)^\s*\d+\s+\d+\s+(\d+)\s+(mmcblk0\w*)\s*$',inventory)}
for dev in ('mmcblk0boot0','mmcblk0boot1'):
    sizes[dev] = int(shell(f'cat /sys/class/block/{dev}/size').strip()) * 512
names = {target: name for name, target in re.findall(r'(?m)\s([\w-]+)\s+->\s+/dev/block/(mmcblk0\w*)\s*$',inventory)}
if len([key for key in names if re.fullmatch(r'mmcblk0p\d+',key)]) != 75 or names.get('mmcblk0p75') != 'userdata':
    raise SystemExit('Unexpected partition map; stopped.')
jobs = [(name,'/dev/block/'+dev,sizes[dev]) for dev,name in names.items() if dev != 'mmcblk0' and name != 'userdata']
jobs.sort(key=lambda job: job[2])
jobs += [('gpt-primary','/dev/block/mmcblk0',1024*1024,0,True), ('gpt-backup','/dev/block/mmcblk0',1024*1024,sizes['mmcblk0']-1024*1024,True)]
print(f'{OUT.resolve()} | {len(jobs)} images | {sum(x[2] for x in jobs)} bytes',flush=True)
ok,fail = [],{}
def run(job):
    for attempt in range(2):
        try:
            return export(*job)
        except Exception as error:
            if attempt:
                raise
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    pending={pool.submit(run,job):job[0] for job in jobs}
    for future in concurrent.futures.as_completed(pending):
        name=pending[future]
        try:
            row=future.result()
            ok.append(row)
            print(f'{len(ok)}/{len(jobs)} verified: {name}',flush=True)
        except Exception as error:
            fail[name]=str(error)
            print(f'FAILED {name}: {error}',flush=True)
        (OUT/'backup-status.json').write_text(json.dumps({'verified':ok,'failed':fail,'pending':len(jobs)-len(ok)-len(fail),'excluded':['userdata','RPMB'],'notes':'Live partition images, not a single point-in-time snapshot. No restore test.'},indent=2)+'\n')
        (OUT/'SHA256SUMS').write_text(''.join(row['sha256']+'  '+row['name']+'.img\n' for row in sorted(ok,key=lambda row:row['name'])))
print(f'Completed. {len(ok)}/{len(jobs)}. Failed: {fail}',flush=True)
raise SystemExit(bool(fail))
