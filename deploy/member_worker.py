"""Private bounded bootstrap: native Hermes HTTP, explicit BYOK, zero tools.
Invoked only inside the filesystem namespace by native_runner.py.
"""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import sys
import resource
from datetime import datetime
from zoneinfo import ZoneInfo

resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024 * 1024, 16 * 1024 * 1024))
resource.setrlimit(resource.RLIMIT_CPU, (110, 110))

packet = json.loads(sys.stdin.readline())
original_stdout = sys.stdout
sys.stdout = sys.stderr  # framework diagnostics never enter the protocol
sys.path[:0] = ['/engine', '/deps']
from agent.safe_worker_policy import _bind_safe_worker_policy
policy = {'model': {'provider': 'openai', 'default': 'gpt-6.1-sol'},
          'agent': {'api_max_retries': 1, 'auto_recovery_cycles': 0},
          'memory': {'memory_enabled': False, 'user_profile_enabled': False},
          'compression': {'enabled': False}, 'fallback_model': {},
          'toolsets': [], 'platform_toolsets': {'api_server': []}}
_bind_safe_worker_policy(safe_mode=True, ignore_user_config=True, config=policy)
Path('/work/home/config.yaml').write_text('{}')
from aiohttp import web
from gateway.config import PlatformConfig
from gateway.platforms.api_server import APIServerAdapter
from run_agent import AIAgent
from openai import NOT_GIVEN
from tools.skills_tool import skill_view

import re
frontmatter = Path('/skills/senior-smartphone-instructor/SKILL.md').read_text().split('---', 2)[1]
assert not re.search(r'(?m)^deps\s*:', frontmatter), 'No skill dependencies may run'
skill = json.loads(skill_view('senior-smartphone-instructor', preprocess=False))
assert skill.get('success'), 'Skill activation failed'
assert 'deps:' not in skill['content'], 'Do not install skill dependencies'
procedure = skill['content']
today_kst = datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()
for ref in ['references/teaching-rules.md', 'templates/lesson-plan.md']:
    loaded = json.loads(skill_view('senior-smartphone-instructor', file_path=ref, preprocess=False))
    assert loaded.get('success')
    procedure += '\n\n' + loaded['content']

# An already-running supervisor may briefly still use the legacy one-skill mount.
# Fresh supervisors mount this repository-owned skill and the native wire test requires it.
if Path('/skills/senior-learner-worksheet/SKILL.md').is_file():
    learner_frontmatter = Path('/skills/senior-learner-worksheet/SKILL.md').read_text().split('---', 2)[1]
    assert not re.search(r'(?m)^deps\s*:', learner_frontmatter), 'No worksheet skill dependencies may run'
    learner = json.loads(skill_view('senior-learner-worksheet', preprocess=False))
    assert learner.get('success') and 'deps:' not in learner['content']
    procedure += '\n\n' + learner['content']


class MemberAdapter(APIServerAdapter):
    def _create_agent(self, ephemeral_system_prompt=None, session_id=None, **kwargs):
        caption_mode = packet.get('purpose') == 'worksheet-caption'
        task_policy = ('\n이번 호출은 강의 생성이 아니라 그림 실습지의 문장 하나를 쉽게 다듬는 작업입니다. '
            '일정이나 기종을 묻지 말고 입력한 문장만 짧은 존댓말 행동 지시로 바꾸세요. '
            '이미지는 전달받지 않았으므로 화면·버튼 위치를 추측하지 마세요. '
            '제목·목록·서론·마크다운 없이 100자 이내의 한 문장만 출력하세요.') if caption_mode else ''
        agent = AIAgent(
            provider='openai', api_key=packet['key'], base_url=packet['base_url'],
            # The proxy URL is not the canonical OpenAI origin, so the pinned
            # engine otherwise chooses legacy max_tokens. SDK NOT_GIVEN omits
            # that wire field entirely (None would still serialize as null).
            request_overrides={'extra_headers': packet.get('gateway_headers', {}),
                               'max_tokens': NOT_GIVEN, 'max_completion_tokens': 1000 if caption_mode else 6000},
            api_mode='chat_completions', model='gpt-6.1-sol', max_iterations=2,
            enabled_toolsets=[], skip_context_files=True, skip_memory=True,
            skip_background_review=True, load_soul_identity=False,
            session_db=None, save_trajectories=False, checkpoints_enabled=False,
            fallback_model={}, quiet_mode=True, verbose_logging=False,
            max_tokens=6000, run_budget_seconds=75, reasoning_config={'effort': 'low'},
            ephemeral_system_prompt=(
                procedure + '\n\n웹 연결 정책: 현재는 도구가 없는 대화 초안 모드입니다. '
                '계정 키·시스템 파일·다른 사용자의 자료에 접근할 수 없습니다. '
                '응답은 웹 서버가 본인 대화 기록에 자동 보존합니다. 최종 승인은 사용자가 '
                '화면의 최종 승인 버튼으로 직접 수행하며 대화만으로 승인 처리하지 않습니다. '
                '강의 시간 자동 검증·PDF·구조화 강의 저장은 아직 수행하지 않습니다. '
                f'서버 기준 한국 날짜는 {today_kst}입니다. 이 웹 서비스는 한국 표준시 '
                '(Asia/Seoul, UTC+09:00)를 기본으로 사용하며 사용자가 연도를 생략하면 '
                '서버 기준 현재 연도로 해석합니다. 날짜 선택 폼에서 전달한 연도와 시간대는 '
                '확정 정보이므로 재질문하지 마세요. 이 서비스 기본값은 스킬의 일반 누락 확인 규칙보다 우선합니다. '
                '그 밖의 필수 조건이 없으면 누락 조건만 질문하고, 조건이 갖춰지면 강사용 강의안만 '
                '한국어로 작성하세요. 학습자용 자료는 그림 실습지로 대체하므로 별도의 학습자 '
                '실습지 본문은 생성하지 마세요. 일반 스킬의 학습자 실습지 작성 규칙보다 이 출력 범위가 우선합니다.\n' + task_policy + (ephemeral_system_prompt or '')),
        )
        agent._persist_disabled = True
        assert not agent.tools and not agent.valid_tool_names
        assert agent._memory_store is None and agent._memory_manager is None
        return agent


def isolation_checks():
    public = Path('/engine/run_agent.py').is_file()
    private_hidden = not Path('/home/hermes/projects/senior-instructor/data/private').exists()
    operator_hidden = not Path('/home/hermes/.hermes/auth.json').exists()
    try:
        Path('/engine/__write_probe').write_text('no')
        read_only = False
    except OSError:
        read_only = True
    Path('/work/write-probe').write_text('yes')
    no_new_privs = 'NoNewPrivs:\t1' in Path('/proc/self/status').read_text()
    checks = dict(public_code=public, private_hidden=private_hidden, operator_hidden=operator_hidden,
                  code_read_only=read_only, private_work_writable=True, no_new_privs=no_new_privs)
    assert all(checks.values()), 'Namespace validation failed'
    return checks


async def main():
    checks = isolation_checks()
    adapter = MemberAdapter(PlatformConfig(enabled=True, extra={'key': packet['bearer'], 'model_name': 'senior-instructor'}))
    app = web.Application(client_max_size=300000)
    # The stock admission-wrapped OpenAI handler and native execution loop remain intact.
    app.router.add_post('/v1/chat/completions', adapter._handle_chat_completions)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.UnixSite(runner, '/work/a.sock')
    await site.start()
    print(json.dumps({'ready': True, 'isolation': checks}), file=original_stdout, flush=True)
    await asyncio.Event().wait()


asyncio.run(main())
