import json, urllib.request
for port in (8765,8766):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=2) as r:
        assert r.status==200 and json.load(r)['status']=='ok'
    print(f'Port {port}: health OK')
print('Infrastructure reachable; this does not validate the unfinished handler.')
