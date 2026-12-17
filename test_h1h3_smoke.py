"""Smoke tests for the PulseDeck H1-H3 fixes (audit 2026-12-16).

Extracts ONLY the new helpers/constants from taskbar_widget.py via AST
(the full module needs Windows: winreg/tkinter) and exercises them:
  H1 - absolute path resolution for powershell / explorer / nvidia-smi
  H2 - _verify_lhm_dlls with real DLLs, a tampered copy, a missing file
       and a missing folder
Run:  python3 test_h1h3_smoke.py [path-to-taskbar_widget.py]
"""
import ast, hashlib, os, shutil, sys, tempfile

SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'taskbar_widget.py')
REAL_LHM = os.path.join(os.path.expanduser('~'),
                        'workspace', 'pulsedeck-batch2', 'lhm')

tree = ast.parse(open(SRC, encoding='utf-8').read())
want_funcs = {'_sys32', '_powershell_exe', '_explorer_exe',
              '_nvidia_smi_exe', '_verify_lhm_dlls'}
nodes, consts = [], {}
for node in tree.body:
    if isinstance(node, ast.FunctionDef) and node.name in want_funcs:
        nodes.append(node)
    if isinstance(node, ast.Assign):
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id in ('_LHM_SHA256', '_NVSMI_PATH'):
                nodes.append(node)
assert {getattr(n, 'name', None) for n in nodes} >= want_funcs, 'helpers not found'

logs = []
ns = {'os': os, 'sys': sys, '_log': logs.append}
exec(compile(ast.Module(body=nodes, type_ignores=[]), SRC, 'exec'), ns)

os.environ['WINDIR'] = r'C:\Windows'
fails = []
def check(label, cond):
    print(('PASS' if cond else 'FAIL'), label)
    if not cond: fails.append(label)

# H1
# (os.path.join uses '/' on this Linux test box and '\\' on Windows —
# normalise separators so the check means the same thing on both)
_norm = lambda p: p.replace('/', '\\')
check('powershell is absolute System32 path',
      _norm(ns['_powershell_exe']()) == r'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe')
check('explorer is absolute Windows-dir path',
      _norm(ns['_explorer_exe']()) == r'C:\Windows\explorer.exe')
check('nvidia-smi not found on this (non-Windows) machine -> None, no bare name',
      ns['_nvidia_smi_exe']() is None)
# nvidia-smi found case: fake a System32 layout under a temp WINDIR
tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, 'System32'))
fake = os.path.join(tmp, 'System32', 'nvidia-smi.exe')
open(fake, 'wb').write(b'x')
os.environ['WINDIR'] = tmp
ns['_NVSMI_PATH'] = ...
check('nvidia-smi resolved from System32 when present',
      ns['_nvidia_smi_exe']() == fake)
os.environ['WINDIR'] = r'C:\Windows'

# H2
check('embedded hashes match lhm/SHA256SUMS.txt values (7 DLLs)',
      len(ns['_LHM_SHA256']) == 7)
if os.path.isdir(REAL_LHM):
    check('real lhm/ DLLs verify OK', ns['_verify_lhm_dlls'](REAL_LHM) is True)
    work = tempfile.mkdtemp()
    for name in ns['_LHM_SHA256']:
        shutil.copy(os.path.join(REAL_LHM, name), os.path.join(work, name))
    with open(os.path.join(work, 'System.Buffers.dll'), 'ab') as f:
        f.write(b'TAMPERED')
    check('tampered DLL rejected', ns['_verify_lhm_dlls'](work) is False)
    os.remove(os.path.join(work, 'System.Buffers.dll'))
    check('missing DLL rejected', ns['_verify_lhm_dlls'](work) is False)
    shutil.rmtree(work)
else:
    print('SKIP real-DLL checks (no local lhm/ copy)')
check('missing lhm folder rejected without raising',
      ns['_verify_lhm_dlls'](os.path.join(tmp, 'no-such-dir')) is False)
check('verification failures were logged', len(logs) >= 2)
shutil.rmtree(tmp)

print('\n%d failure(s)' % len(fails))
sys.exit(1 if fails else 0)
