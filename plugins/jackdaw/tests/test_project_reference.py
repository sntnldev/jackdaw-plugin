"""A handoff must survive different worktree paths and Git transport URLs."""
import hashlib
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from jackdaw_workflow import project_reference


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True, capture_output=True, text=True)


def test_worktrees_and_clones_find_the_same_project_without_exposing_credentials(tmp_path):
    repo = tmp_path / 'repo'
    repo.mkdir()
    git(repo, 'init', '-q')
    git(repo, '-c', 'user.name=Pilot', '-c', 'user.email=pilot@example.invalid', 'commit', '-q', '--allow-empty', '-m', 'fixture')
    worktree = tmp_path / 'codex-worktree'
    git(repo, 'worktree', 'add', '-q', '--detach', str(worktree))
    assert project_reference(repo) == project_reference(worktree)
    git(repo, 'remote', 'add', 'origin', 'https://alice:fixture-secret@git.example/Team/Repo.git')
    clone = tmp_path / 'claude-clone'
    git(tmp_path, 'clone', '-q', str(repo), str(clone))
    git(clone, 'remote', 'set-url', 'origin', 'git@git.example:Team/Repo.git')
    expected = hashlib.sha256(b'git:git.example/Team/Repo').hexdigest()
    assert project_reference(repo) == project_reference(worktree) == project_reference(clone) == expected
    git(clone, 'remote', 'set-url', 'origin', 'https://git.example/Team/Another.git')
    assert project_reference(clone) != expected


def test_directory_without_git_keeps_a_local_private_identity(tmp_path):
    assert project_reference(tmp_path) == hashlib.sha256(str(tmp_path.resolve()).encode()).hexdigest()
