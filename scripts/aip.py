#!/usr/bin/env python3
"""Optional POSIX helper for All-in-Project. Contracts are data, never commands."""
import argparse
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from aip_policy import Blocked, label, require, route, schedule
from aip_state import Store, STATES, digest, fold, new, read_json, snapshot

VERSION = '2.0.0'
READS = ('status','scope','evidence','resume','converge')


def parser():
    p = argparse.ArgumentParser(description='AIP 本地核验。只在可信仓库使用；不自动授予权限。',allow_abbrev=False)
    p.add_argument('--version',action='version',version='all-in-project '+VERSION)
    p.add_argument('--repo',default='.',help='目标 Git 工作树根目录')
    p.add_argument('--home',default='~/.local/state/all-in-project',help='工作树之外的私有状态目录')
    p.add_argument('--id',default='default',help='当前任务 ID')
    sub = p.add_subparsers(dest='op',required=True)
    def command(name,help_):
        return sub.add_parser(name,help=help_,allow_abbrev=False)
    command('route','仅给流程建议').add_argument('query')
    plan = command('plan','只算依赖和并行建议，不派工')
    plan.add_argument('file')
    plan.add_argument('--done',action='append',default=[])
    plan.add_argument('--active',action='append',default=[])
    plan.add_argument('--spent',type=int)
    command('init','记录干净工作树和验收标准').add_argument('file')
    for name, help_ in zip(READS,('重算状态','检查路径边界','只读事件账','续工建议','逐项核验')):
        command(name,help_)
    command('checkpoint','记录下一步，不执行').add_argument('note')
    recover = command('reconcile','确认中断的执行者已停并撤销旧证据')
    recover.add_argument('--stopped',action='store_true',required=True)
    recover.add_argument('--note',required=True)
    review = command('review','录入明确绑定候选的审查声明')
    review.add_argument('--by',required=True)
    review.add_argument('--kind',choices=['self','independent'],required=True)
    review.add_argument('--verdict',choices=['approve','changes','decision'],required=True)
    review.add_argument('--note',required=True)
    check = command('check','仅运行操作者明确给出的可信 argv：AC --trusted -- 程序 参数')
    check.add_argument('ac')
    check.add_argument('--timeout',type=int,default=45)
    check.add_argument('--trusted',action='store_true',required=True)
    assess = command('assess','录入行为观察，SATISFIED 必须关联本轮成功 run')
    assess.add_argument('ac')
    assess.add_argument('status',choices=STATES)
    assess.add_argument('--note',required=True)
    assess.add_argument('--run',type=int)
    complete = command('complete','只关闭本地目标，不发布')
    for x in (review,assess,complete):
        x.add_argument('--snapshot',required=True)
    return p


def execute(argv, repo, timeout):
    """Trusted checks only. No shell expansion or execution of commands from files."""
    start = time.monotonic()
    timed_out = False
    with tempfile.TemporaryFile() as out:
        proc = subprocess.Popen(argv, cwd=repo, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=subprocess.STDOUT, shell=False, start_new_session=True)
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if timed_out or proc.poll() is None:
                try:
                    os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(timeout=5)
        out.seek(0,2)
        size = out.tell()
        out.seek(0)
        result_hash = hashlib.file_digest(out,'sha256').hexdigest()
    return dict(exit=proc.returncode,timeout=timed_out,output_bytes=size,output_sha256=result_hash,
                elapsed_ms=round(1000*(time.monotonic()-start)))


def check(args, argv, store, data, facts):
    require(argv and 0 < args.timeout <= 3600, 'supply -- followed by explicit argv; timeout 1..3600')
    require(facts['review_valid'], 'review this revision first')
    stamp = facts['snapshot']
    identity = dict(ac=args.ac,program=Path(argv[0]).name,argv_sha256=digest(json.dumps(argv).encode()))
    begin = store.add(data,'begin',stamp,**identity)
    try:
        run = execute(argv, store.repo, args.timeout)
    except OSError as exc:
        run = dict(exit=None,error=type(exc).__name__,timeout=False)
    try:
        end = snapshot(store.repo,data['base'],data['branch'],data['plan'])
        unchanged = end['snapshot'] == stamp
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError):
        unchanged = False
    passed = unchanged and run['exit'] == 0 and not run['timeout']
    receipt = store.add(data,'check',stamp,**identity,**run,begin=begin['seq'],
                        unchanged=unchanged,passed=passed)
    return {'receipt':receipt}, passed


def handle(args, argv):
    op = args.op
    require(not argv or op == 'check','only check accepts command arguments')
    if op == 'route': return route(args.query), True
    if op == 'plan': return schedule(read_json(args.file),args.done,args.active,args.spent), True
    require(os.name=='posix','state commands require POSIX locking')
    store = Store(args.repo,args.home,args.id)
    with (nullcontext() if op in READS else store.lock()):
        if op == 'init':
            require(not store.path.exists(),'task already exists; use resume or a new id')
            data = new(store.repo,read_json(args.file))
            store.save(data)
            return {'base':data['base'],'state':str(store.path),'criteria':data['plan']['criteria']}, True
        data = store.read()
        if op == 'evidence':
            return {'events':data['events'],'historical_only':True}, True
        now = snapshot(store.repo,data['base'],data['branch'],data['plan'])
        facts = fold(data,now)
        stamp = now['snapshot']
        if op == 'scope': return now, not now['outside']
        if op == 'converge': return facts, facts['ready']
        if op in ('status','resume'):
            cp = facts['checkpoint']
            facts['checkpoint_stale'] = bool(cp and cp['snapshot'] != stamp)
            facts['grants_write'] = False
            return facts, True
        if op == 'reconcile':
            require(facts['pending'], 'no interrupted check')
            return store.add(data,op,stamp,note=label(args.note)), True
        require(not facts['pending'],'active or interrupted check; verify executor before reconcile')
        if op == 'checkpoint':
            return store.add(data,op,stamp,note=label(args.note)), True
        require(now['paths'] and not now['outside'], 'empty change or outside scope; inspect scope')
        if hasattr(args,'snapshot'):
            require(args.snapshot == stamp,'stale snapshot; inspect status')
        if hasattr(args,'ac'):
            require(args.ac in facts['criteria'],'unknown acceptance criterion')
        if op == 'review':
            require(not (facts['requires_independent'] and args.kind=='self' and args.verdict=='approve'),
                    'independent review required')
            return store.add(data,op,stamp,by=label(args.by),kind_of_review=args.kind,
                             verdict=args.verdict,note=label(args.note)), True
        if op == 'check': return check(args,argv,store,data,facts)
        if op == 'assess':
            if args.status == 'SATISFIED':
                receipt = facts['criteria'][args.ac]['check']
                require(receipt and receipt['passed'] and receipt['seq'] == args.run,
                        'need matching successful run for this revision and criterion')
            return store.add(data,op,stamp,ac=args.ac,status=args.status,
                             note=label(args.note),run=args.run), True
        require(op == 'complete','unknown operation')
        if not facts['ready']: return facts, False
        if not facts['completed']:
            require(snapshot(store.repo,data['base'],data['branch'],data['plan']) == now,
                    'revision changed during completion')
            store.add(data,'complete',stamp)
        return fold(data,now), True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    split = argv.index('--') if '--' in argv else len(argv)
    cli = parser()
    args = cli.parse_args(argv[:split])
    if args.op == 'check':
        if split+1 >= len(argv) or not argv[split+1] or not 0 < args.timeout <= 3600:
            cli.error('check requires -- followed by explicit argv; timeout 1..3600')
    elif split < len(argv):
        cli.error('only check accepts command arguments')
    try:
        result, ok = handle(args,argv[split+1:])
    except (Blocked,ValueError,TypeError,KeyError,AttributeError,OSError,RuntimeError,subprocess.SubprocessError) as exc:
        result, ok = {'error':str(exc)[:350]},False
    print(json.dumps(dict(ok=ok, op=args.op, data=result),ensure_ascii=False))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
