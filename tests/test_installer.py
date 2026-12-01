import importlib.util
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('build_installer', ROOT/'scripts/build-installer.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)


def test_generated_installer_has_no_drift():
    assert (ROOT/'install.sh').read_text()==builder.render()


def test_installer_pipe_help():
    script=(ROOT/'install.sh').read_text()
    p=subprocess.run(['bash','-s','--','--help'],input=script,text=True,capture_output=True,check=True)
    assert 'run locally on the server' in p.stdout
    assert 'USER@' not in p.stdout


def test_installer_syntax_and_no_ssh_clone():
    subprocess.run(['bash','-n',str(ROOT/'install.sh')],check=True)
    text=(ROOT/'install.sh').read_text()
    assert 'git clone' not in text and '--target' not in text
    assert "curl --noproxy '*' -4fsS" in text
    assert 'sudo ssh' not in text
    assert 'bash -s -- "$1"' in text
    assert "'allowInsecure': False" in text
    assert '/var/lib/v2kit/output' in text
    assert 'qr.print_ascii' in text
    assert '--adopt-existing' in text


def test_invalid_flag_stops_before_mutation():
    script=(ROOT/'install.sh').read_text()
    p=subprocess.run(['bash','-s','--','--target','u@host'],input=script,text=True,capture_output=True)
    assert p.returncode==2 and 'Unknown option' in p.stderr

def test_generated_python_heredocs_compile():
    import re
    script=(ROOT/'install.sh').read_text()
    count=0
    for tag in ['PY','V2KIT_PLAN_PY','V2KIT_LOCAL_PY','V2KIT_CHECK_DEPS_PY','V2KIT_TUNE_PY','V2KIT_KERNEL_PY']:
        pattern=r"<<'"+tag+r"'[^\n]*\n(.*?)\n"+tag+r"(?:\n|$)"
        for match in re.finditer(pattern,script,re.S):
            compile(match.group(1),'<generated-'+tag+'>','exec')
            count+=1
    assert count>=7

def test_documented_shell_commands_parse():
    import re
    for name in ('README.md','docs/NETWORK.md','docs/KERNELS.md','docs/CLIENTS.md'):
        text=(ROOT/name).read_text()
        assert '\ne```' not in text
        for block in re.findall(r'```bash\n(.*?)\n```',text,re.S):
            subprocess.run(['bash','-n'],input=block,text=True,check=True)

def test_repository_links_and_publish_default():
    import re
    for name in ('README.md', 'AGENTS.md', 'docs/NETWORK.md', 'docs/KERNELS.md'):
        text = (ROOT / name).read_text()
        links = re.findall(r'https://raw\.githubusercontent\.com/[^\s`]+', text)
        assert links, name
        assert all(url.startswith('https://raw.githubusercontent.com/solstyx/v2kit/main/') for url in links), name
    assert 'REPO="${1:-solstyx/v2kit}"' in (ROOT / 'scripts/publish.sh').read_text()
