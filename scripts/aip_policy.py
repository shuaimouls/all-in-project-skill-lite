"""Deterministic hints. This module cannot grant permission or run tasks."""
import re


class Blocked(ValueError):
    """An input or a precondition is not sufficient for safe progress."""


def require(ok, message):
    if not ok:
        raise Blocked(message)


def label(value, what="text"):
    require(isinstance(value, str) and value.strip() and len(value) <= 2000, f"invalid {what}")
    return value.strip()


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value),
            "invalid id; use ASCII letters, digits, dot, dash or underscore")
    return value


def path_rule(value):
    s = label(value, "path")
    parts = s.removesuffix('/').split('/')
    require(s == value and not any(c in s for c in '\\:*?[]\0') and
            all(p and p.lower() not in ('.', '..', '.git') for p in parts) and
            all(ord(c) >= 32 for c in s), 'use repo-relative literal files or directories ending in /')
    return s


def covers(rules, path):
    return any(path == r or (r.endswith('/') and path.startswith(r)) for r in rules)


def strings(values, mapper=identifier):
    require(type(values) is list, 'expected list')
    return [mapper(v) for v in values]


def route(query):
    """A conservative hint for terse requests, not a language model or approval detector."""
    s = label(query).casefold().strip()
    def has(pattern):
        return bool(re.search(pattern, s))
    high = has(r'权限|退款|扣费|扣款|计费|费率|余额|隐私|迁移|公共接口|对外接口|公开接口|鉴权|生产|billing|authz|migration|permission|payment|public api')
    external = has(r'\b(push|merge|deploy|release|publish|rebase|reset)\b|推送|发布|上线|部署|发版|合并分支|删库|远端|安装依赖|生产|操作真实|删除分支')
    read = has(r'只读|只(?:想|要|需)?(?:看|查|评|审|分析|解释|给|说|做诊断|比较)|先(?:看|评估|分析|讨论)|不要(?:做)?(?:改|动|写|执行|实现|修|操作)|别(?:改|动|写|修|执行)|不(?:修改|动|改|写|落盘|执行|要动)|暂不|解释|可行性|评估|审查|评审|诊断|read[ -]?only|do not|don.t (?:edit|write|change)|review|inspect|explain|no changes')
    if read:
        mode, ref = 'ReadOnly', 'audit'
    elif has(r'矛盾|语义冲突|没决定|尚未决|需求冲突|二选一|待定|conflicting requirements') or external:
        mode, ref = 'Decision', 'review' if external else 'audit'
    elif has(r'接着上次|续工|接手|断点|恢复进度|继续上次|中断恢复|resume'):
        mode, ref = 'Resume', 'resume'
    elif has(r'初始化|从零|接入旧|接入老|项目规划|版本切分|bootstrap|from scratch'):
        mode, ref = 'Bootstrap', 'bootstrap'
    elif has(r'多工作域|多仓|整个系统|多个团队|长期目标|自动推进|持续推进|全系统|架构重构|重构架构|\bgoal\b|multi.repo'):
        mode, ref = 'Complex', 'goal'
    elif high or has(r'跨模块|前后端|新增功能|新功能|新增接口|新增页面|新需求|业务规则|兼容性|导出功能|跨端|new feature|cross.module'):
        mode, ref = 'Feature', 'change'
    elif has(r'修复|报错|异常|崩溃|不生效|等价重构|重构|bug|fix |crash|regression'):
        mode, ref = 'Standard', 'standard'
    elif has(r'错别字|错字|文案|按钮颜色|标题颜色|间距|字体|重命名变量|改注释|改标题|一次性脚本|typo|button colou?r|rename variable'):
        mode, ref = 'Quick', 'quick'
    elif has(r'实现|开发|修改|优化|调整|补充测试|编写|写一个|implement|refactor|update |add tests'):
        mode, ref = 'Standard', 'standard'
    else:
        mode, ref = 'Unclear', 'audit'
    return dict(mode=mode, risk='high' if high or external else 'normal',
                reference=f'references/{ref}.md', external_gate=external, grants_write=False)


def validate(plan):
    require(isinstance(plan, dict), 'plan must be an object')
    fields = {'goal','mode','risk','scope','criteria','tasks','limit','budget'}
    require(not (plan.keys() - fields), 'unknown goal fields')
    label(plan.get('goal'), 'goal')
    mode, risk = plan.get('mode'), plan.get('risk')
    require(mode in ('Quick','Standard','Feature','Complex'), 'invalid mode')
    require(risk in ('normal','high'), 'invalid risk')
    require(risk != 'high' or mode in ('Feature','Complex'), 'high risk needs Feature or Complex')
    scope = strings(plan.get('scope'), path_rule)
    require(scope, 'missing scope')
    criteria = plan.get('criteria')
    require(isinstance(criteria, dict) and criteria, 'missing acceptance criteria')
    for k, v in criteria.items():
        identifier(k)
        label(v, 'acceptance criterion')
    tasks = plan.get('tasks', [])
    require(type(tasks) is list and len(tasks) <= 500, 'invalid task count')
    for key in ('budget','limit'):
        n = plan.get(key, 1)
        require(type(n) is int and n > 0, 'invalid '+key)
    known = {}
    for t in tasks:
        require(isinstance(t,dict) and not (t.keys()-{'id','owner','writes','reads','resources','after'}),
                'invalid task fields')
        tid = identifier(t.get('id'))
        identifier(t.get('owner'))
        require(tid not in known, 'duplicate task')
        known[tid] = set(strings(t.get('after', [])))
        w = strings(t.get('writes'), path_rule)
        r = strings(t.get('reads', []), path_rule)
        require((r or w) and all(covers(scope, f) for f in w), 'task lacks bounds or writes outside scope')
        strings(t.get('resources', []))
    satisfied = set()
    while len(satisfied) < len(known):
        wave = {k for k, deps in known.items() if deps <= satisfied} - satisfied
        require(wave, 'dependency cycle or missing dependency')
        satisfied.update(wave)
    return plan


def overlap(a, b):
    if a['owner'] == b['owner'] or set(a.get('resources', [])) & set(b.get('resources', [])):
        return True
    for first, second in ((a,b),(b,a)):
        for x in first['writes']:
            for y in second['writes'] + second.get('reads', []):
                if covers([x], y) or covers([y], x) or x.startswith(y+'/') or y.startswith(x+'/'):
                    return True
    return False


def schedule(plan, done=(), active=(), spent=None):
    validate(plan)
    units = {t['id']:t for t in plan.get('tasks', [])}
    done, active = set(done), set(active)
    require(not (done & active) and (done | active) <= units.keys(), 'inconsistent task status')
    deps = lambda t: set(t.get('after', [])) - done
    require(all(not deps(units[k]) for k in done | active), 'unmet dependency in supplied status')
    running = [units[k] for k in sorted(active)]
    require(all(not overlap(t, other) for i,t in enumerate(running) for other in running[:i]),
            'active units conflict')
    minimum = len(done | active)
    spent = minimum if spent is None else spent
    require(type(spent) is int and spent >= minimum, 'spent cannot omit completed/active work')
    budget = plan.get('budget', len(units)) - spent
    slots = plan.get('limit', 1) - len(active)
    require(slots >= 0, 'active count exceeds limit')
    ready, waiting = [], {}
    for k, t in units.items():
        if k in done | active:
            continue
        conflicts = [o['id'] for o in running if overlap(t, o)]
        if deps(t): waiting[k] = {'after': sorted(deps(t))}
        elif conflicts: waiting[k] = {'conflict': conflicts}
        elif budget <= 0: waiting[k] = {'reason':'budget'}
        elif slots <= 0: waiting[k] = {'reason':'limit'}
        else:
            ready.append(k)
            running.append(t)
            budget -= 1
            slots -= 1
    return dict(ready=ready, waiting=waiting, remaining=max(0,budget), advisory=True)
