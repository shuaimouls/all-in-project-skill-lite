"""Git snapshots and an atomic, per-checkout event ledger. No git writes."""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import stat
import subprocess
import tempfile

from aip_policy import Blocked, covers, identifier, require, validate


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    d = {}
    for k,v in pairs:
        require(k not in d, 'duplicate JSON key')
        d[k] = v
    return d


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique)


def git(repo, *args):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0')
    cmd = ['git', '-c', 'core.fsmonitor=false', '-c', 'core.fileMode=true',
           '-c', 'diff.ignoreSubmodules=none', '-C', str(repo), *args]
    result = subprocess.run(cmd, env=env, capture_output=True, timeout=20, stdin=subprocess.DEVNULL)
    require(result.returncode == 0, 'git '+args[0]+' failed; verify repository, history and branch')
    return result.stdout


def ref(repo):
    require(Path(os.fsdecode(git(repo,'rev-parse','--show-toplevel').rstrip(b'\n'))).resolve() == repo,
            'use the checkout root')
    return (git(repo, 'rev-parse', '--verify', 'HEAD').decode().strip(),
            git(repo, 'symbolic-ref', '--quiet', 'HEAD').decode().strip())


def literal_name(raw):
    # Git produces literal pathnames, not patterns from the goal file.
    name = raw.decode('utf-8')
    require(all(p and p.lower() not in ('.','..','.git') for p in name.split('/')),
            'invalid repository-relative Git path')
    return name


def changed_names(raw):
    """Read both sides of every --raw -z record. Rename detection is off."""
    if not raw:
        return set()
    records = raw.split(b'\0')
    require(records.pop() == b'' and len(records) % 2 == 0, 'truncated diff')
    paths = set()
    for i in range(0, len(records), 2):
        fields = records[i].split()
        require(len(fields) == 5 and fields[0].startswith(b':') and fields[4] in
                (b'A', b'M', b'D', b'T'), 'unsupported Git diff record')
        modes = {fields[0][1:],fields[1]}
        require(modes <= {b'000000',b'100644',b'100755'},
                'changed link, submodule or special file not supported')
        paths.add(literal_name(records[i+1]))
    return paths


def snapshot(repo, base, branch, plan):
    head, current = ref(repo)
    require(branch == current, 'branch changed; reconcile before resuming')
    require(len(base) in (40,64) and all(c in '0123456789abcdef' for c in base), 'bad base')
    git(repo,'merge-base','--is-ancestor',base,head)
    require(not git(repo,'ls-files','-u','-z'), 'unresolved index conflicts')
    flags = git(repo, 'ls-files', '-v', '-z')
    require(all(p.startswith(b'H ') for p in flags.split(b'\0') if p),
            'sparse, skip-worktree or assume-unchanged index not supported')
    diff = ('diff','--no-ext-diff','--no-textconv','--ignore-submodules=none',
            '--no-renames','--raw','-z')
    raw = git(repo,'ls-files','--others','--exclude-standard','-z')
    untracked = {literal_name(p) for p in raw.split(b'\0') if p}
    unindexed = changed_names(git(repo,*diff,'--')) | untracked
    staged = changed_names(git(repo,*diff,'--cached','HEAD','--'))
    require(not staged.intersection(unindexed), 'partly staged file: tested tree differs from index')
    committed = changed_names(git(repo,*diff,base,head,'--'))
    paths = sorted(committed | staged | unindexed)
    index = git(repo,'ls-files','--stage','-z')
    changes = []
    for name in paths:
        f = repo / name
        require(f.resolve().is_relative_to(repo) and not f.is_symlink(), 'symlink path not supported')
        try:
            info = f.lstat()
        except FileNotFoundError:
            changes.append([name,'deleted'])
            continue
        require(stat.S_ISREG(info.st_mode), 'changed submodule, link or special file not supported')
        with f.open('rb') as fp:
            filehash = hashlib.file_digest(fp,'sha256').hexdigest()
        changes.append([name,info.st_mode,filehash])
    require(ref(repo) == (head,current), 'HEAD changed during snapshot')
    stamp = digest(json.dumps([str(repo),branch,base,head,digest(index),changes,plan],
                              sort_keys=True).encode())
    return dict(snapshot=stamp,head=head,branch=current,paths=paths,
                outside=[p for p in paths if not covers(plan['scope'],p)])


def new(repo, plan):
    validate(plan)
    base, branch = ref(repo)
    now = snapshot(repo,base,branch,plan)
    require(not now['paths'],'start in a clean committed checkout; do not discard local edits')
    return dict(schema=1, root=str(repo), plan=plan, base=base, branch=branch, events=[])


class Store:
    def __init__(self, repo, home, name):
        self.repo = Path(repo).resolve(strict=True)
        self.home = Path(home).expanduser().resolve()
        require(not self.home.is_relative_to(self.repo), 'keep state outside checkout')
        self.folder = self.home / digest(os.fsencode(self.repo))
        self.path = self.folder / (identifier(name)+'.json')
        require(not self.folder.is_symlink() and not self.path.is_symlink(), 'invalid state link')

    @contextmanager
    def lock(self):
        # Writer lock covers the complete check, not just the JSON rewrite.
        import fcntl
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self.folder.stat()
        require(info.st_uid == os.getuid() and not (info.st_mode & 0o077),'need private state directory')
        fd = os.open(self.folder / 'writer.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as e:
                raise Blocked('another writer or check is active') from e
            yield
        finally:
            os.close(fd)

    def read(self):
        require(self.path.is_file(),'no state for this checkout and id')
        data = read_json(self.path)
        require(isinstance(data,dict) and data.get('schema') == 1 and data.get('root') == str(self.repo),
                'wrong ledger version or checkout')
        validate(data['plan'])
        for i, e in enumerate(data['events'],1):
            require(e['seq'] == i and e['type'] in EVENT_TYPES,'invalid event history')
        return data

    def save(self, data):
        fd, temp = tempfile.mkstemp(dir=self.folder, prefix='.aip-')
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as stream:
                json.dump(data,stream,ensure_ascii=False,indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp,self.path)
            parent = os.open(self.folder,os.O_RDONLY)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
        finally:
            Path(temp).unlink(missing_ok=True)

    def add(self, data, kind, snap, **details):
        e = dict(seq=len(data['events'])+1,type=kind,at=datetime.now(timezone.utc).isoformat(),
                 snapshot=snap,**details)
        data['events'].append(e)
        self.save(data)
        return e


EVENT_TYPES = {'checkpoint','review','begin','check','assess','reconcile','complete'}
STATES = ['SATISFIED','PARTIAL','MISSING','CONTRADICTED','UNVERIFIED']


def fold(data, now):
    """Replay same-candidate facts only. A new review invalidates prior checks."""
    plan = data['plan']
    independent = plan['risk']=='high' or plan['mode'] in ('Feature','Complex')
    pending = review = checkpoint = None
    checks, assessments, closed = {}, {}, False
    for e in data['events']:
        kind = e['type']
        if kind == 'begin': pending = e
        elif kind in ('check','reconcile'): pending = None
        if kind == 'checkpoint': checkpoint = e
        if kind == 'reconcile' or e['snapshot'] != now['snapshot']:
            review, checks, assessments, closed = None, {}, {}, False
            continue
        if kind == 'review':
            review, checks, assessments, closed = e, {}, {}, False
        elif kind in ('begin','check'):
            closed = False
            assessments.pop(e['ac'], None)
            checks.pop(e['ac'], None)
            if kind == 'check': checks[e['ac']] = e
        elif kind == 'assess':
            assessments[e['ac']] = e
            closed = False
        elif kind == 'complete': closed = True
    blockers = []
    if pending: blockers.append('interrupted_or_active_check')
    if now['outside']: blockers.append('outside_scope')
    if not now['paths']: blockers.append('empty_change')
    review_valid = bool(review and review['verdict'] == 'approve' and
                        (not independent or review['kind_of_review'] == 'independent'))
    if not review_valid:
        blockers.append('need_independent_review' if independent else 'need_review')
    criteria = {}
    for ac, expected in plan['criteria'].items():
        observation = assessments.get(ac,{})
        receipt = checks.get(ac,{})
        status = observation.get('status','UNVERIFIED')
        if status == 'SATISFIED' and (not receipt.get('passed') or observation.get('run') != receipt.get('seq')):
            status = 'UNVERIFIED'
        if status != 'SATISFIED': blockers.append(ac+':'+status)
        criteria[ac] = dict(expected=expected,status=status,check=receipt or None,
                            observed=observation.get('note'))
    ready = not blockers
    return dict(**now,goal=plan['goal'],base=data['base'],criteria=criteria,review=review,
                requires_independent=independent,review_valid=review_valid,checkpoint=checkpoint,pending=pending,
                blockers=blockers,ready=ready,completed=bool(ready and closed),
                next=blockers[0] if blockers else ('finished' if closed else 'complete'))
