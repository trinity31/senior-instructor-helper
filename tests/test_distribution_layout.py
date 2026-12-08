"""Folder-only distribution contracts; never read live data or credentials."""
from pathlib import Path
import unittest
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap

ROOT = Path(__file__).resolve().parents[1]


class TestDistributionLayout(unittest.TestCase):
    def test_both_existing_skills_are_project_owned(self):
        required = {
            'senior-smartphone-instructor': [
                'SKILL.md', 'references/teaching-rules.md',
                'references/data-contract.md', 'templates/lesson-plan.md',
                'templates/learner-practice.md', 'templates/review-practice.md',
                'scripts/validate_lecture.py',
            ],
            'senior-learner-worksheet': ['SKILL.md'],
        }
        for name, files in required.items():
            for relative in files:
                with self.subTest(skill=name, file=relative):
                    self.assertTrue((ROOT / 'skills' / name / relative).is_file(),
                                    f'Missing bundled skill: {name}/{relative}')

    def test_native_runner_uses_only_relocated_bundled_skills(self):
        with tempfile.TemporaryDirectory(prefix='senior-layout-') as td:
            root = Path(td) / 'relocated source 한글'
            (root / 'deploy').mkdir(parents=True)
            shutil.copyfile(ROOT / 'deploy/native_runner.py', root / 'deploy/native_runner.py')
            shutil.copytree(ROOT / 'skills', root / 'skills')
            (root / 'data/runtime').mkdir(parents=True)
            (root / 'data/runtime/manifest.json').write_text(json.dumps({
                'python_root': '/public-python', 'dependencies': '/public-deps',
                'engine': '/public-engine', 'python': '/public-python/bin/python',
            }))
            script = textwrap.dedent('''
                import importlib.util, sys
                from pathlib import Path
                root = Path(sys.argv[1])
                spec = importlib.util.spec_from_file_location('relocated_runner', root/'deploy/native_runner.py')
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                class Captured(BaseException): pass
                def inspect_launch(argv, **kwargs):
                    for name in ['senior-smartphone-instructor', 'senior-learner-worksheet']:
                        target = '/skills/' + name
                        i = argv.index(target)
                        assert argv[i-2] == '--ro-bind'
                        assert argv[i-1] == str(root/'skills'/name), 'skill is outside relocated project'
                        assert (Path(argv[i-1])/'SKILL.md').is_file()
                    assert str(root) not in argv, 'whole project must not be mounted'
                    assert not any('.hermes/profiles/' in arg for arg in argv)
                    raise Captured()
                module.subprocess.Popen = inspect_launch
                try:
                    module.generate('synthetic-layout-key', [{'role':'user','content':'layout only'}],
                                    _fixture_base_url='http://127.0.0.1:1/v1')
                except Captured:
                    print('RELOCATED_MOUNTS_OK')
                else:
                    raise AssertionError('launch was not inspected')
            ''')
            result = subprocess.run([sys.executable, '-B', '-c', script, str(root)],
                                    cwd=td, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('RELOCATED_MOUNTS_OK', result.stdout)

    def test_offline_tests_use_bundled_validator(self):
        with tempfile.TemporaryDirectory(prefix='senior-test-layout-') as td:
            root = Path(td)
            shutil.copytree(ROOT / 'tests', root / 'tests', ignore=shutil.ignore_patterns('__pycache__'))
            script = textwrap.dedent('''
                import importlib.util, sys
                from pathlib import Path
                root=Path(sys.argv[1])
                for name,attr,suffix in [
                    ('test_skill_skeleton','SKILL_ROOT','skills/senior-smartphone-instructor'),
                    ('test_lecture_validation','SCRIPT','skills/senior-smartphone-instructor/scripts/validate_lecture.py'),
                    ('test_lecture_storage','VALIDATOR','skills/senior-smartphone-instructor/scripts/validate_lecture.py'),
                ]:
                    spec=importlib.util.spec_from_file_location(name,root/'tests'/(name+'.py'))
                    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
                    assert getattr(module,attr)==root/suffix, name+' still depends on a live profile'
                print('RELOCATED_TEST_PATHS_OK')
            ''')
            env = {k:v for k,v in os.environ.items() if k not in {'SENIOR_SKILL_ROOT','SENIOR_VALIDATOR_PATH'}}
            result = subprocess.run([sys.executable,'-B','-c',script,str(root)],
                                    cwd=td,env=env,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn('RELOCATED_TEST_PATHS_OK',result.stdout)

    def test_runtime_provisioner_has_no_operator_source_paths(self):
        import ast
        tree = ast.parse((ROOT/'deploy/init_agent_runtime.py').read_text())
        literals = [node.value for node in ast.walk(tree) if isinstance(node,ast.Constant) and isinstance(node.value,str)]
        self.assertFalse(any('/home/hermes/' in value for value in literals),
                         'runtime provisioner still requires this operator installation')

    def test_export_source_excludes_private_and_runtime_files(self):
        script=ROOT/'scripts/export_source.py'
        self.assertTrue(script.is_file(), 'source-only exporter is missing')
        import importlib.util
        import zipfile
        spec=importlib.util.spec_from_file_location('source_export_under_test',script)
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(prefix='senior-export-') as td:
            root=Path(td)/'project';root.mkdir()
            public={'README.md':'public docs','requirements-auth.txt':'httpx\n',
                    'web/manage.py':'# public entrypoint',
                    'skills/senior-smartphone-instructor/SKILL.md':'public skill',
                    'skills/senior-learner-worksheet/SKILL.md':'public web skill',
                    '.env.example':'SENIOR_SECRET_KEY=\n'}
            private=['.env','.env.backup','data/private/master.key','data/db/auth.sqlite3',
                     'evidence/report.json','.venv/lib/private.py',
                     '.browser-deps/library.so','web/__pycache__/private.pyc',
                     'taste/mobile-prototyping-kit/source.png']
            for relative,content in [*public.items(),*((p,'PRIVATE_SENTINEL') for p in private)]:
                path=root/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(content)
            output=Path(td)/'source.zip';result=module.export_source(root,output)
            with zipfile.ZipFile(output) as z:
                names=z.namelist()
                for p in public:self.assertIn('senior-instructor/'+p,names)
                for p in private:self.assertNotIn('senior-instructor/'+p,names)
                self.assertFalse(any(b'PRIVATE_SENTINEL' in z.read(p) for p in names))
                self.assertEqual(result['file_count'],len(names))
                manifest=json.loads(z.read('senior-instructor/SOURCE-MANIFEST.json'))
                self.assertEqual(manifest['payload_file_count'],len(public))

    def test_test_scratch_does_not_require_operator_home(self):
        old='/home/'+'hermes/.hermes/cache/scratch'
        candidates=[ROOT/'web/server/authsite/settings_test.py',
                    *ROOT.glob('web/server/accounts/test_*.py'),
                    ROOT/'deploy/verify_worksheets_public.py']
        for path in candidates:
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertNotIn(old,path.read_text(), 'hard-coded test scratch path')

    def test_git_ignore_excludes_runtime_and_reference_material(self):
        with tempfile.TemporaryDirectory(prefix='senior-git-ignore-') as td:
            root=Path(td)
            shutil.copyfile(ROOT/'.gitignore',root/'.gitignore')
            subprocess.run(['git','init','-q',str(root)],check=True,capture_output=True)
            private=['data/private/master.key','evidence/report.json','.env',
                     '.env.production','.venv/lib/private.py','.browser-cache/browser',
                     '.browser-deps/library.so','taste/mobile-prototyping-kit/source.png']
            result=subprocess.run(['git','-c','core.excludesFile=/dev/null','-C',str(root),
                                   'check-ignore','--no-index','--stdin'],
                                  input='\n'.join(private)+'\n',capture_output=True,text=True)
            self.assertEqual(set(result.stdout.splitlines()),set(private))
            result=subprocess.run(['git','-c','core.excludesFile=/dev/null','-C',str(root),
                                   'check-ignore','--no-index','.env.example'],capture_output=True)
            self.assertEqual(result.returncode,1,'blank config example must remain distributable')

    def test_provisioner_rejects_wrong_runtime_revision_before_writing_private_state(self):
        import io
        import tarfile
        with tempfile.TemporaryDirectory(prefix='senior-provision-') as td:
            root=Path(td)/'relocated';(root/'deploy').mkdir(parents=True)
            shutil.copyfile(ROOT/'deploy/init_agent_runtime.py',root/'deploy/init_agent_runtime.py')
            shutil.copyfile(ROOT/'hermes-runtime.lock.json',root/'hermes-runtime.lock.json')
            source=root/'data/runtime/hermes-source';source.mkdir(parents=True)
            bindir=Path(td)/'bin';bindir.mkdir()
            git=bindir/'git'
            git.write_text('#!'+sys.executable+'\n'+textwrap.dedent('''
                import io,sys,tarfile
                if 'rev-parse' in sys.argv:
                    print('0'*40)
                else:
                    buf=io.BytesIO()
                    with tarfile.open(fileobj=buf,mode='w') as archive:
                        data=b'# fixture only';info=tarfile.TarInfo('run_agent.py');info.size=len(data)
                        archive.addfile(info,io.BytesIO(data))
                    sys.stdout.buffer.write(buf.getvalue())
            '''));git.chmod(0o700)
            env={**os.environ,'PATH':str(bindir)+os.pathsep+os.environ.get('PATH',''),
                 'SENIOR_HERMES_SOURCE':str(source)}
            result=subprocess.run([sys.executable,'-B',str(root/'deploy/init_agent_runtime.py')],
                                  cwd=td,env=env,capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0,'wrong pinned engine was accepted')
            self.assertFalse((root/'data/runtime/manifest.json').exists())
            self.assertFalse((root/'data/private').exists())

    def test_unix_transport_supports_long_relocated_project_paths(self):
        import importlib.util
        import socket
        spec=importlib.util.spec_from_file_location('long_path_runner',ROOT/'deploy/native_runner.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        helper=getattr(module,'agent_socket',None)
        self.assertTrue(callable(helper),'Unix socket transport still depends on host path length')
        with tempfile.TemporaryDirectory(prefix='senior-long-socket-') as td:
            work=Path(td)/('long-project-'*12)/'job';work.mkdir(parents=True)
            self.assertGreater(len(str(work/'a.sock').encode()),108)
            fd=os.open(work,os.O_RDONLY|os.O_DIRECTORY)
            try:
                with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
                    server.bind(f'/proc/self/fd/{fd}/a.sock');server.listen(1)
                    with helper(work) as address:
                        self.assertLess(len(address.encode()),108)
                        handle=int(address.split('/')[-2])
                        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
                            client.settimeout(2);client.connect(address)
                            connection,_=server.accept()
                            with connection:
                                client.sendall(b'layout');self.assertEqual(connection.recv(6),b'layout')
                                connection.sendall(b'OK');self.assertEqual(client.recv(2),b'OK')
                    with self.assertRaises(OSError):os.fstat(handle)
            finally:os.close(fd)
            link=Path(td)/'untrusted-link';link.symlink_to(work,target_is_directory=True)
            with self.assertRaises(OSError):
                with helper(link):pass


if __name__ == '__main__':
    unittest.main()
