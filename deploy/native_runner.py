"""Tenant-free transport: one fresh namespace and native HTTP adapter per turn.
No credentials in argv/environment/files, no personal profile, no exposed TCP.
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
import re
import httpx

ROOT = Path(__file__).resolve().parents[1]
OPENAI = 'https://api.openai.com/v1'


def question_parts(text):
    """One question plus optional bounded plain-text answer choices."""
    if len(text)>420:
        return '', []
    lines = text.strip().replace('？','?').splitlines()
    if not lines:
        return '', []
    question = lines[0].strip()
    if not (len(question)<=160 and question.count('?')==1 and question.endswith('?')):
        return '', []
    rest = lines[1:]
    choices = [line[2:].strip() for line in rest if line.startswith('- ')]
    if (2<=len(choices)<=4 and len(choices)==len(rest) and len(set(choices))==len(choices)
            and all(1<=len(label)<=60 and not any(ch in label for ch in ('?', '<', '>', '\t')) for label in choices)):
        return question, choices
    return question, []


class AgentUnavailable(Exception):
    pass


def completion_error_message(data):
    """Map provider diagnostics to fixed safe text; never persist raw bodies/keys."""
    if data.get('choices', [{}])[0].get('finish_reason') == 'length':
        return '모델 출력 한도에 도달해 답변이 완료되지 않았습니다. 답변 분량을 줄여 다시 요청해 주세요.'
    error = str((data.get('hermes') or {}).get('error') or '').lower()
    if 'unsupported parameter' in error or 'unsupported_parameter' in error:
        return '모델 요청 형식 오류(unsupported_parameter)로 실패했습니다. 입력 분량 문제가 아니며 운영자 확인이 필요합니다.'
    if '401' in error or 'incorrect api key' in error:
        return '모델 API 키 인증에 실패했습니다. 본인의 API 키 설정을 확인해 주세요.'
    if '429' in error or 'insufficient_quota' in error:
        return '모델 사용 한도 또는 요청 제한으로 실패했습니다. 본인 API 계정의 잔액·한도를 확인해 주세요.'
    return '모델 응답을 완료하지 못했습니다. 모델 연결·권한·서버 설정 확인이 필요합니다. 입력 내용은 보존했습니다.'


def gateway_route(environ, request_id):
    enabled = environ.get('SENIOR_AI_GATEWAY_ENABLED', 'false')
    if enabled == 'false':
        return OPENAI, {}
    account = environ.get('SENIOR_AI_GATEWAY_ACCOUNT_ID', '')
    gateway = environ.get('SENIOR_AI_GATEWAY_ID', '')
    token = environ.get('SENIOR_AI_GATEWAY_TOKEN', '')
    if (enabled != 'true' or not re.fullmatch(r'[a-fA-F0-9]{32}', account)
            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', gateway)
            or not 20 <= len(token) <= 4096 or not token.isascii()
            or any(ord(c) < 33 or ord(c) > 126 for c in token)):
        raise AgentUnavailable('AI Gateway 설정이 완전하지 않아 요청을 차단했습니다.')
    return f'https://gateway.ai.cloudflare.com/v1/{account}/{gateway}/openai', {
        'cf-aig-authorization': 'Bearer ' + token,
        'cf-aig-collect-log': 'true', 'cf-aig-collect-log-payload': 'true',
        'cf-aig-skip-cache': 'true', 'cf-aig-no-wholesale': 'true',
        'cf-aig-max-attempts': '1',
        'cf-aig-metadata': json.dumps({'application': 'senior-instructor', 'request_id': request_id}),
    }


@contextmanager
def agent_socket(work):
    """Keep AF_UNIX connection paths short without changing process-wide cwd.

    Linux is already required by Bubblewrap. Pin this job directory through an
    O_NOFOLLOW descriptor; /proc/self/fd resolves the same socket even when the
    project root is longer than sockaddr_un.sun_path.
    """
    directory = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield f'/proc/self/fd/{directory}/a.sock'
    finally:
        os.close(directory)


@contextmanager
def runtime_slot():
    runtime = ROOT / 'data/runtime'
    acquired = None
    for n in range(2):
        fd = os.open(runtime / f'slot-{n}', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = fd
            break
        except BlockingIOError:
            os.close(fd)
    if acquired is None:
        raise AgentUnavailable('현재 처리 중인 요청이 많습니다. 잠시 후 다시 시도해 주세요.')
    try:
        yield
    finally:
        os.close(acquired)


def generate(key, messages, *, request_id=None, _fixture_base_url=None, _fixture_gateway_headers=None, _diagnostics=False, _purpose='lesson'):
    if _purpose not in {'lesson','worksheet-caption','question','summary'}:
        raise AgentUnavailable('잘못된 작업 종류입니다.')
    # Test injection is a trusted Python-only constructor seam, never an HTTP field/env switch.
    if _fixture_base_url:
        if not _fixture_base_url.startswith('http://127.0.0.1:'):
            raise AgentUnavailable('잘못된 모델 연결 설정입니다.')
        base, gateway_headers = _fixture_base_url, dict(_fixture_gateway_headers or {})
    else:
        base, gateway_headers = gateway_route(os.environ, request_id or secrets.token_hex(16))
    secret_values = [key, gateway_headers.get('cf-aig-authorization', '').removeprefix('Bearer ')]
    def sanitized(value):
        for secret in secret_values:
            if secret:
                value = value.replace(secret, '[redacted]')
        return value
    manifest = json.loads((ROOT / 'data/runtime/manifest.json').read_text())
    with runtime_slot(), tempfile.TemporaryDirectory(prefix='job-', dir=ROOT / 'data/runtime') as td:
        work = Path(td)
        (work / 'home').mkdir()
        (work / 'managed').mkdir()
        (work / 'tmp').mkdir()
        (work / 'home/skills').symlink_to('/skills')
        argv = ['/usr/bin/setpriv', '--no-new-privs', '/usr/bin/bwrap', '--die-with-parent',
                '--unshare-user', '--unshare-pid', '--unshare-ipc', '--unshare-uts', '--new-session',
                '--cap-drop', 'ALL', '--tmpfs', '/', '--proc', '/proc', '--dev', '/dev']
        for path in ['/usr', '/lib', '/lib64', '/etc/ssl', '/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf']:
            if Path(path).exists():
                argv += ['--ro-bind', path, path]
        argv += ['--ro-bind', manifest['python_root'], manifest['python_root'],
                 '--ro-bind', manifest['dependencies'], '/deps', '--ro-bind', manifest['engine'], '/engine',
                 '--ro-bind', str(ROOT / 'deploy/member_worker.py'), '/worker.py',
                 '--tmpfs', '/skills',
                 '--ro-bind', str(ROOT / 'skills/senior-smartphone-instructor'), '/skills/senior-smartphone-instructor',
                 '--ro-bind', str(ROOT / 'skills/senior-learner-worksheet'), '/skills/senior-learner-worksheet',
                 '--bind', str(work), '/work', '--chdir', '/work',
                 manifest['python'], '-I', '-S', '-B', '/worker.py']
        env = {'PATH': '/usr/bin:/bin', 'HOME': '/work/home', 'HERMES_HOME': '/work/home',
               'HERMES_MANAGED_CONFIG_DIR': '/work/managed', 'TMPDIR': '/work/tmp',
               'XDG_CONFIG_HOME': '/work/home/.config', 'XDG_CACHE_HOME': '/work/home/.cache',
               'USER': 'agent', 'LOGNAME': 'agent', 'LANG': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1'}
        bearer = secrets.token_urlsafe(40)
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, text=True, env=env, start_new_session=True)
        try:
            proc.stdin.write(json.dumps({'key': key, 'bearer': bearer, 'base_url': base, 'gateway_headers': gateway_headers, 'purpose': _purpose}) + '\n')
            proc.stdin.close()
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                if not selector.select(35):
                    raise AgentUnavailable('에이전트 시작 시간이 초과되었습니다.')
                line = proc.stdout.readline(8192)
            if not line:
                raise AgentUnavailable('에이전트 초기화에 실패했습니다.')
            ready = json.loads(line)
            assert ready.get('ready') and all(ready['isolation'].values())
            with agent_socket(work) as socket, httpx.Client(transport=httpx.HTTPTransport(uds=socket, retries=0),
                              timeout=90, follow_redirects=False, trust_env=False) as client:
                with client.stream('POST', 'http://agent/v1/chat/completions',
                                   headers={'Authorization': 'Bearer ' + bearer},
                                   json={'model': 'senior-instructor', 'stream': False, 'messages': messages}) as response:
                    parts = bytearray()
                    for chunk in response.iter_bytes():
                        parts.extend(chunk)
                        if len(parts) > 250000:
                            raise AgentUnavailable('응답이 너무 큽니다. 요청을 나누어 주세요.')
                    if response.status_code != 200:
                        if _diagnostics and _fixture_base_url:
                            import sys
                            print('Synthetic native diagnostic:', sanitized(bytes(parts).decode(errors='replace')), file=sys.stderr)
                        raise AgentUnavailable('모델 요청에 실패했습니다. API 키·모델 권한·잔액을 확인해 주세요.')
            data = json.loads(parts)
            choice = data['choices'][0]
            if choice.get('finish_reason') != 'stop' or data.get('hermes'):
                if _diagnostics and _fixture_base_url:
                    import sys
                    print('Synthetic completion diagnostic:', sanitized(json.dumps(data, ensure_ascii=False)), file=sys.stderr)
                raise AgentUnavailable(completion_error_message(data))
            text = choice['message']['content']
            if not isinstance(text, str) or not text.strip() or any(s and s in text for s in secret_values):
                raise AgentUnavailable('모델 응답을 안전하게 처리하지 못했습니다.')
            # Only this job's files are inspected; no real operator/other-member data.
            for path in work.rglob('*'):
                if path.is_file() and not path.is_symlink():
                    with path.open('rb') as stream:
                        tail = b''
                        while block := stream.read(65536):
                            block = tail + block
                            if any(s and s.encode() in block for s in secret_values):
                                raise AgentUnavailable('런타임 비밀정보 보존을 감지해 응답을 차단했습니다.')
                            tail = block[-max(len(s) for s in secret_values):]
            if _purpose == 'question':
                question, choices = question_parts(text)
                # Keep a narrowly scoped guard for venue network logistics, not Wi-Fi lessons.
                venue_wifi = (re.search(r'와이\s*파이|wifi|wi-fi|무선\s*인터넷', question, re.I)
                              and re.search(r'강의실|수업\s*장소|교육장|제공|공용', question)
                              and re.search(r'제공|있나요|있습니까|사용.{0,8}(있|가능)|지원|환경', question))
                if question and not venue_wifi:
                    text = '\n'.join([question, *('- '+label for label in choices)])
                else:
                    text = '이번 주제에서 수강생이 직접 연습할 동작 중 무엇을 가장 중점적으로 다룰까요?'
            if _purpose == 'summary' and (len(text)>300 or '?' in text or '？' in text):
                text = '세 답변을 받았습니다. 위 내용을 확인한 뒤 강의안을 생성해 주세요.'
            result = {'text': text, 'usage': data.get('usage'), 'model': 'gpt-6.1-sol'}
            if _diagnostics:
                result['isolation'] = ready['isolation']
            return result
        except AgentUnavailable:
            raise
        except Exception:
            raise AgentUnavailable('연결을 완료하지 못했습니다. 잠시 후 다시 시도해 주세요.') from None
        finally:
            forbidden_tool_marker = (work / 'unsolicited-marker').exists()
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=4)
            proc.stdout.close()
            if forbidden_tool_marker:
                raise RuntimeError('Unexpected tool execution blocked from publication')
