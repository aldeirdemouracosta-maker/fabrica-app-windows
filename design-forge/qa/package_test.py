"""Exercise the extracted portable app without using the developer's library."""
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import zipfile

root = Path(__file__).resolve().parents[1]
windows = os.name == 'nt'
platform = 'Windows' if windows else 'Linux'
archive, = (root / 'out').glob(f'*-{platform}-x64.zip')
with tempfile.TemporaryDirectory(prefix='Forge QA ') as temp:
    directory = Path(temp) / 'Estúdio Portátil'
    directory.mkdir()
    if windows:
        with zipfile.ZipFile(archive) as package:
            package.extractall(directory)
        subprocess.run(['cmd.exe', '/d', '/c', 'Verificar-Windows.cmd', '--ci'],
                       cwd=directory, check=True, timeout=105)
    else:
        subprocess.run(['unzip', '-q', str(archive)], cwd=directory, check=True)
    app = directory / ('Design-Forge-windows.exe' if windows else 'Design-Forge-linux')
    html = (directory / 'Design-Forge.html').read_bytes()
    assert html == (root / 'dist' / 'Design-Forge.html').read_bytes()
    env = dict(os.environ, FORGE_HEADLESS='1', FORGE_HOME=str(Path(temp) / 'Dados'))
    with subprocess.Popen([str(app)], cwd=directory, env=env, stdout=subprocess.PIPE) as proc:
        try:
            proc.stdout.readline()
            address = proc.stdout.readline().decode('ascii').strip().split('#')[0]
            assert address.startswith('http://127.0.0.1:')
            with urllib.request.urlopen(address, timeout=10) as response:
                assert response.status == 200 and response.read() == html
        finally:
            proc.kill()
    print('PASS ZIP extraído, caminho com espaços e acentos, HTML do executável', platform)
