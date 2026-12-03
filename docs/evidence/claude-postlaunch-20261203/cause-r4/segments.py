"""r4(12-03, claude-postlaunch-20261203) — 실제 운용 구간 분리. 보존된 파일만 읽는다(네트워크·SSH·DB 호출 없음).

cause_summary.build 가 원천 목록에 'timeline' 이 있을 때만 부른다. 'timeline' 이 없는 12-01·12-02 원천의 결과는 r3 와 같다.

원칙
- 세션 started_epoch(세션 실행의 시작)와 감시 인수·임대 부여 시각은 다른 축이다. 같은 started_epoch 가 이어지면 승계이며 새 세션·새 주문으로 세지 않는다.
- 구간 경계: backend 컨테이너 기동(이미지·productBootId), source 전환 의도, 감시 보류 표지, 사용자 승인·인계 표지 소비, 임대 최초 부여,
  임대 입증 구간의 시작/끝, 마지막 관측점. Docker 자동 재시작 횟수는 계획 재생성을 세지 않으므로 경계 판단에 쓰지 않는다.
- 임대 유효는 '입증된 구간'만 유효 운용으로 센다. 관측점 사이를 이어 붙이는 규칙(제품·감시기 코드 근거):
    * 제품(SupervisionLease): 임대는 메모리에만 있다 → 기동이 바뀌면 임대 없음. 살아 있는 임대의 갱신만 renewCount+1, 만료 뒤 재부여는 0부터.
    * 감시기(lease_keeper): 한 감시기는 RENEW_SECONDS(30초) 이상 간격으로만 POST 한다.
    * 같은 boot 의 유효 관측 a1(t1, 남은 r1, 횟수 c1) → a2(t2, c2): t2 ≤ t1+r1 이면 겹친다. 아니면 그 사이 만료·재부여가 있었다면
      재부여 시각 ≥ t1+r1 이므로 c2 ≤ floor((t2-t1-r1)/30). 따라서 c2 가 그보다 크면 사이에 만료가 없었다 → [t1, t2+r2] 연속.
    * 이 규칙은 한 감시기만 갱신할 때만 쓴다: 두 관측의 주감시 PID 가 같을 때만 잇는다. 아니면 각 관측의 [t, t+r] 만 입증이다.
    * 시계 축: 서버 시계(server)로 기록된 관측만 쓴다. 다른 축·불명이면 입증에 쓰지 않는다.
- 관측점에서 임대가 없었다는 것은 그 시점만 말한다. 점 사이를 '무임대 연속'으로 확정하지 않는다(유효 입증 0초로만 센다).
- 부모 러너의 생존 여부로 주·보조 감시의 종료를 판단하지 않는다. 감시 생존은 주·보조 프로세스 관측만 쓴다.
- 세션 수명 주문 수는 이전 실행 주문을 포함한다. 같은 세션의 두 관측 사이 수명 주문 수 차이만 '그 사이 새 주문 행'으로 쓴다
  (주문 행을 지우지 않는다는 제품 전제 — 원천 목록에 근거를 적은 경우만). 끝점이 없으면 미확정이다.
"""
import hashlib
import json
import math
import pathlib
from datetime import datetime, timedelta, timezone

UNCOLLECTED = '미수집'
UNCONFIRMED = '미확정'
NOT_APPLICABLE = '해당 없음'
KST = timezone(timedelta(hours=9))
SERVER = 'server'
NO_LEASE_ALERT = 'DYN94_RUNNING_WITHOUT_VALID_LEASE'


def ts(v):
    """ISO(Z·오프셋, 나노초 허용) 또는 epoch 숫자/문자열 → epoch 초(float). 해석할 수 없으면 None(추정 없음)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    try:
        return float(s)
    except ValueError:
        pass
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    head, sep, tail = s.partition('.')
    if sep:
        n = 0
        while n < len(tail) and tail[n].isdigit():
            n += 1
        digits, rest = tail[:n], tail[n:]   # 소수부의 앞쪽 숫자만(오프셋의 숫자를 섞지 않는다)
        s = head + '.' + digits[:6].ljust(6, '0') + rest
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        return None   # 시간대 없는 시각은 축을 모르므로 쓰지 않는다
    return d.timestamp()


def kst(t):
    return datetime.fromtimestamp(t, KST).strftime('%m-%d %H:%M:%S') if isinstance(t, (int, float)) else t


# ── 원천 모양별 관측점·사건 ──────────────────────────────────────────

def _point(src, at, clock=SERVER):
    return {'at': ts(at), 'src': src, 'clock': clock, 'started': None, 'image': None, 'boot': None, 'source': None,
            'lease': None, 'dyn94': None, 'live203': None, 'monitor': None, 'input_guard': None}


def _db(d, p):
    if not isinstance(d, dict):
        return
    x = d.get('dyn94')
    if isinstance(x, dict):   # 배포 status 의 before.json 모양: {'status', 'started_epoch', ...}
        ids = x.get('order_ids')
        p['dyn94'] = {'status': x.get('status'), 'started_epoch': x.get('started_epoch'),
                      'orders': x.get('orders', len(ids) if isinstance(ids, list) else None)}
    elif 'dyn94' in d:
        p['dyn94'] = {'status': x, 'started_epoch': d.get('started_epoch'), 'orders': d.get('dyn_orders', d.get('dyn94_orders'))}
    y = d.get('live203')
    if isinstance(y, dict):
        p['live203'] = {'status': y.get('status'), 'orders': y.get('orders')}
    elif 'live203' in d:
        p['live203'] = {'status': y, 'orders': d.get('live_orders', d.get('live203_orders'))}


def _backend(b, p):
    if isinstance(b, dict):
        p['started'] = ts(b.get('started'))
        p['image'] = b.get('image')


def _lease(lease, p, target):
    if not isinstance(lease, dict):
        return
    p['boot'] = lease.get('productBootId') or p['boot']
    t = [x for x in lease.get('targets') or [] if x.get('target') == target]
    if t and isinstance(t[0].get('valid'), bool):
        rm = t[0].get('remainingMillis')
        p['lease'] = {'valid': t[0]['valid'], 'remaining_s': rm / 1000.0 if t[0]['valid'] and isinstance(rm, (int, float)) else None,
                      'renew_count': t[0].get('renewCount') if isinstance(t[0].get('renewCount'), int) else None,
                      'holder': t[0].get('leaseHolder')}


def from_night_sample(doc, src, target):
    """야간 유한 관측 표본(observe.py): 임대 상세는 없고 경보만 있다. 경보 정의: dyn94 RUNNING 이고 대상 valid=true 가 없을 때."""
    p = _point(src, doc.get('at'))
    _backend(doc.get('backend'), p)
    _db(doc.get('db'), p)
    alerts = doc.get('alerts')
    if isinstance(alerts, list) and (p['dyn94'] or {}).get('status') == 'RUNNING':
        # RUNNING 인데 경보가 없으면 valid=true 가 있었다는 뜻이지만 남은 시간·횟수가 없어 그 시점만 말한다.
        p['lease'] = {'valid': NO_LEASE_ALERT not in alerts, 'remaining_s': None, 'renew_count': None, 'holder': None}
    ig = doc.get('input_guard')
    if isinstance(ig, dict):
        p['input_guard'] = {'key': '%s:%s' % (ig.get('market'), ig.get('timeframe')), 'status': ig.get('status')}
    return [p], []


def from_read(doc, src, target):
    """감시·배포 읽기(adopt/runtime-final/execguard/user-handover read). db 또는 state 를 쓴다."""
    p = _point(src, doc.get('at'))
    _backend(doc.get('backend'), p)
    _db(doc.get('db') if 'db' in doc else doc.get('state'), p)
    _lease(doc.get('lease'), p, target)
    p['source'] = doc.get('source')
    events = []
    ph = doc.get('phase') if isinstance(doc.get('phase'), dict) else None
    if ph is not None:
        procs = doc.get('processes') or {}
        def alive(*names):
            for n in names:
                x = procs.get(n)
                if isinstance(x, dict):
                    v = x.get('alive_matching', x.get('matches_job') if x.get('exists') else False)
                    return v if isinstance(v, bool) else None
            return None
        p['monitor'] = {'primary_pid': ph.get('observer_pid'), 'watchdog_pid': ph.get('watchdog_pid'), 'phase': ph.get('phase'),
                        'primary_alive': alive('primary', 'observer'), 'watchdog_alive': alive('watchdog'),
                        'runner_alive': alive('runner'), 'manifest': doc.get('manifest_sha256'),
                        'hold': doc.get('hold'), 'final': doc.get('runner_final') or doc.get('observer_final')}
    g = doc.get('lease_granted')
    if isinstance(g, dict) and g.get('first_grant') is True and ts(g.get('at')) is not None:
        events.append({'at': ts(g['at']), 'kind': 'LEASE_FIRST_GRANT', 'boot': g.get('product_boot_id'),
                       'ttl': g.get('ttl_seconds'), 'monitor_pid': (ph or {}).get('observer_pid'), 'src': src})
    if doc.get('approval_at'):
        events.append({'at': ts(doc['approval_at']), 'kind': 'USER_APPROVAL', 'src': src})
    hc = doc.get('handover_consumed')
    if isinstance(hc, dict):
        events.append({'at': ts(hc.get('at')), 'kind': 'HANDOVER_MARKERS_CONSUMED', 'src': src})
        for name in sorted(((hc.get('spec') or {}).get('block_dir_expected') or {})):
            if name.startswith('BLOCKED-'):   # 이전 감시의 보류 표지. 이름 끝의 UTC 시각만 쓴다(사유는 이 원천에 없다)
                stamp = name.rsplit('-', 1)[-1].replace('.json', '')
                try:
                    at = datetime.strptime(stamp, '%Y%m%dT%H%M%S%fZ').replace(tzinfo=timezone.utc).timestamp()
                except ValueError:
                    at = None
                if at is not None:
                    events.append({'at': at, 'kind': 'PREVIOUS_MONITOR_BLOCK_MARKER', 'name': name,
                                   'reason': UNCOLLECTED + '(표지 이름만 있음)', 'src': src})
    run_lock = doc.get('run_lock')
    if isinstance(run_lock, dict) and ts(run_lock.get('at')) is not None:
        events.append({'at': ts(run_lock['at']), 'kind': 'MONITOR_RUN_LOCK', 'mode': run_lock.get('mode'),
                       'started_epoch': run_lock.get('started_epoch'), 'src': src})
    return [p], events


def from_deploy_status(doc, src, target):
    """배포 작업 status.json: 단계 파일마다 시각이 있다. 컨테이너 상태는 관측점, 의도·오류는 사건."""
    points, events = [], []
    for step, v in doc.items():
        if not isinstance(v, dict) or ts(v.get('at')) is None:
            continue
        at = ts(v.get('at'))
        if 'containers' in v or 'backend' in v:
            p = _point(src + '#' + step, v['at'])
            _backend((v.get('containers') or {}).get('backend') or v.get('backend'), p)
            _db(v.get('db') if 'db' in v else v.get('state'), p)
            _lease(v.get('lease'), p, target)
            p['source'] = v.get('source')
            points.append(p)
        if step == 'activation-intent.json' and v.get('source'):
            events.append({'at': at, 'kind': 'SOURCE_SWITCH_INTENT', 'source': v['source'], 'image': v.get('image'), 'src': src})
        if step == 'restart-intent.json':
            events.append({'at': at, 'kind': 'PLANNED_RESTART_INTENT', 'image': v.get('image'), 'reason': v.get('reason'), 'src': src})
        if step == 'error.json':
            events.append({'at': at, 'kind': 'MAINTENANCE_STOPPED', 'reason': v.get('reason'), 'src': src})
    return points, events


SHAPES = {'night_sample': from_night_sample, 'read': from_read, 'deploy_status': from_deploy_status}


def load_timeline(tl, base_dir, target):
    """원천 목록 → (관측점, 사건, 읽은 원천). 해시가 다르면 읽지 않는다. 묶음(glob)은 '이름 해시' 줄의 해시로 대조한다."""
    points, events, inputs = [], [], []
    for item in tl['sources']:
        if 'glob' in item:
            files = sorted((base_dir / item['dir']).glob(item['glob']))
            listing = ''.join('%s %s\n' % (f.name, hashlib.sha256(f.read_bytes()).hexdigest()) for f in files)
            got = hashlib.sha256(listing.encode()).hexdigest()
            if got != item['listing_sha256'] or len(files) != item['count']:
                raise RuntimeError('SOURCE_HASH_MISMATCH:' + item['dir'])
            inputs.append({'path': item['dir'] + '/' + item['glob'], 'count': len(files), 'listing_sha256': got})
            pairs = [(item['dir'] + '/' + f.name, f.read_bytes()) for f in files]
        else:
            raw = (base_dir / item['path']).read_bytes()
            got = hashlib.sha256(raw).hexdigest()
            if got != item['sha256']:
                raise RuntimeError('SOURCE_HASH_MISMATCH:' + item['path'])
            inputs.append({'path': item['path'], 'sha256': got})
            pairs = [(item['path'], raw)]
        for name, raw in pairs:
            ps, es = SHAPES[item['shape']](json.loads(raw), name, target)
            for p in ps:
                p['clock'] = item.get('clock')
            points += [p for p in ps if p['at'] is not None]
            events += [e for e in es if e.get('at') is not None]
    return points, events, inputs


# ── 계산 ─────────────────────────────────────────────────────────────

def container_starts(points):
    """관측된 backend 기동 시각마다 하나. 같은 기동 시각의 관측에서 productBootId 를 모은다(둘 이상이면 미확정)."""
    out = {}
    for p in points:
        if p['started'] is None:
            continue
        c = out.setdefault(p['started'], {'at': p['started'], 'images': set(), 'boots': set()})
        if p['image']:
            c['images'].add(p['image'])
        if p['boot']:
            c['boots'].add(p['boot'])
    res = []
    for at in sorted(out):
        c = out[at]
        res.append({'at': at, 'image': c['images'].pop() if len(c['images']) == 1 else (UNCONFIRMED if c['images'] else UNCOLLECTED),
                    'boot': c['boots'].pop() if len(c['boots']) == 1 else (UNCONFIRMED if c['boots'] else UNCOLLECTED)})
    return res


def boot_window(starts, t):
    """t 가 속한 기동(그 시각 이전 마지막 기동)과 다음 기동 시각."""
    cur, nxt = None, None
    for s in starts:
        if s['at'] <= t:
            cur = s
        elif nxt is None:
            nxt = s['at']
    return cur, nxt


def lease_anchors(points, events, starts, rule):
    """임대 입증 기준점. 서버 시계 + 기동이 알려진 것만. 최초 부여는 횟수 0·남은 시간 TTL."""
    out = []
    for p in points:
        l = p['lease']
        if p['clock'] != SERVER or not l or l['valid'] is not True:
            continue
        cur, _ = boot_window(starts, p['at'])
        boot = p['boot'] or (cur or {}).get('boot')
        out.append({'t': p['at'], 'r': l['remaining_s'] or 0.0, 'c': l['renew_count'], 'boot': boot,
                    'pid': (p['monitor'] or {}).get('primary_pid'), 'src': p['src']})
    for e in events:
        if e['kind'] == 'LEASE_FIRST_GRANT':
            out.append({'t': e['at'], 'r': float(e.get('ttl') or rule['ttl_seconds']), 'c': 0, 'boot': e.get('boot'),
                        'pid': e.get('monitor_pid'), 'src': e['src'], 'grant': True})
    return sorted(out, key=lambda a: a['t'])


def continuous(a1, a2, rule):
    """두 기준점 사이에 만료가 없었음을 입증할 수 있나. 근거 문자열 또는 None."""
    if a1['boot'] in (None, UNCOLLECTED, UNCONFIRMED) or a1['boot'] != a2['boot']:
        return None
    if a2.get('grant'):
        return None   # 새 최초 부여 = 그 직전에는 살아 있는 임대가 없었다
    if a1['pid'] is None or a1['pid'] != a2['pid']:
        return None   # 같은 감시기 하나의 갱신 간격 전제를 쓸 수 없다
    if a2['t'] <= a1['t'] + a1['r']:
        return 'OVERLAP'
    if not isinstance(a2['c'], int) or not isinstance(a1['c'], int) or a2['c'] < a1['c']:
        return None
    bound = math.floor((a2['t'] - a1['t'] - a1['r']) / rule['renew_min_spacing_seconds'])
    return 'RENEWCOUNT %d > %d' % (a2['c'], bound) if a2['c'] > bound else None


def proven_lease(anchors, starts, rule):
    """입증된 임대 유효 구간 목록. 다음 기동 시각에서 자른다(재기동하면 임대 없음)."""
    ivs = []
    for i, a in enumerate(anchors):
        _, nxt = boot_window(starts, a['t'])
        end = a['t'] + a['r']
        if nxt is not None:
            end = min(end, nxt)
        prev = anchors[i - 1] if i else None
        why = continuous(prev, a, rule) if prev is not None else None
        if ivs and why and ivs[-1]['boot'] == a['boot']:
            ivs[-1]['end'] = max(ivs[-1]['end'], end)
            ivs[-1]['basis'].append(why)
            ivs[-1]['anchors'] += 1
        else:
            ivs.append({'start': a['t'], 'end': end, 'boot': a['boot'], 'basis': ['GRANT' if a.get('grant') else 'POINT'], 'anchors': 1})
    merged = []
    for iv in ivs:   # 같은 기동 안에서 겹치는 단독 구간은 합친다(겹침 자체가 근거)
        if merged and merged[-1]['boot'] == iv['boot'] and iv['start'] <= merged[-1]['end']:
            merged[-1]['end'] = max(merged[-1]['end'], iv['end'])
            merged[-1]['basis'] += ['OVERLAP'] + iv['basis']
            merged[-1]['anchors'] += iv['anchors']
        else:
            merged.append(iv)
    return merged


def overlap(a0, a1, ivs):
    return sum(max(0.0, min(a1, iv['end']) - max(a0, iv['start'])) for iv in ivs)


def build_timeline(tl, base_dir):
    points, events, inputs = load_timeline(tl, base_dir, tl['target'])
    return compute(points, events, tl, inputs)


def compute(points, events, tl, inputs=()):
    """관측점·사건 → 구간 표. 같은 (종류, 시각) 사건은 여러 원천에 있어도 하나로 센다(원천은 모아 둔다)."""
    target = tl['target']
    rule = tl['renew_rule']
    w0, w1 = ts(tl['window'][0]), ts(tl['window'][1])
    points = sorted(points, key=lambda p: p['at'])
    uniq = {}
    for e in sorted(events, key=lambda e: e['at']):
        k = (e['kind'], round(e['at'], 3))
        if k in uniq:
            uniq[k].setdefault('also_in', []).append(e['src'])
        else:
            uniq[k] = dict(e)
    events = list(uniq.values())
    unclocked = [p['src'] for p in points if p['clock'] != SERVER]
    starts = container_starts([p for p in points if p['clock'] == SERVER])
    for s in starts:   # 기동 직전 '계획 재기동 의도'가 있으면 계획으로, 아니면 미확정
        intents = [e for e in events if e['kind'] == 'PLANNED_RESTART_INTENT' and 0 <= s['at'] - e['at'] <= tl.get('intent_max_lead_seconds', 120)]
        s['planned'] = ('PLANNED(%s)' % intents[-1]['src']) if intents else UNCONFIRMED
    anchors = lease_anchors(points, events, starts, rule)
    ivs = proven_lease(anchors, starts, rule)
    in_win = [p for p in points if w0 <= p['at'] < w1 and p['clock'] == SERVER]
    last_obs = in_win[-1]['at'] if in_win else None
    cuts = {w0, w1}
    cuts |= {s['at'] for s in starts if w0 < s['at'] < w1}
    cuts |= {e['at'] for e in events if w0 < e['at'] < w1 and e['kind'] in
             ('LEASE_FIRST_GRANT', 'SOURCE_SWITCH_INTENT', 'PREVIOUS_MONITOR_BLOCK_MARKER', 'USER_APPROVAL', 'MONITOR_RUN_LOCK')}
    cuts |= {x for iv in ivs for x in (iv['start'], iv['end']) if w0 < x < w1}
    if last_obs is not None and last_obs < w1:
        cuts.add(last_obs)
    cuts = sorted(cuts)
    segs = []
    for a, b in zip(cuts, cuts[1:]):
        segs.append(segment(a, b, points, events, starts, ivs, last_obs))
    # 같은 성질의 이웃 구간은 합친다(경계 사건이 없는 칸 나눔 방지)
    merged = []
    for s in segs:
        if merged and same_kind(merged[-1], s):
            m = merged[-1]
            m['end'] = s['end']
            m['seconds'] = round(m['seconds'] + s['seconds'], 3)
            m['lease_proven_seconds'] = round(m['lease_proven_seconds'] + s['lease_proven_seconds'], 3)
            for k in ('no_lease_points', 'valid_points', 'points'):
                m[k] += s[k]
            m['max_point_gap_seconds'] = gap(m, points)
            m['dyn94'] = orders_span(m, points, 'dyn94', tl)
            m['live203'] = live_span(m, points)
            m['input_guard'] = guard_span(m, points)
            m['monitors'] = monitors_span(m, points)
            m['sources_seen'] = sorted({p['source'] for p in points if m['start'] <= p['at'] < m['end'] and p['source']})
            m['events'] += s['events']
        else:
            merged.append(s)
    for s in merged:
        s['start_kst'], s['end_kst'] = kst(s['start']), kst(s['end'])
    return {'target': target, 'window': tl['window'], 'renew_rule': rule, 'inputs': list(inputs), 'unclocked_points': unclocked,
            'container_starts': [dict(s, at_kst=kst(s['at'])) for s in starts if s['at'] < w1],
            'lease_proven': [dict(iv, start_kst=kst(iv['start']), end_kst=kst(iv['end'])) for iv in ivs if iv['end'] > w0 and iv['start'] < w1],
            'events': [dict(e, at_kst=kst(e['at'])) for e in events if w0 <= e['at'] < w1],
            'segments': merged, 'totals': totals(merged, points, w0, w1, last_obs, tl),
            'needed': needed(merged, tl)}


def segment(a, b, points, events, starts, ivs, last_obs):
    cur, _ = boot_window(starts, a)
    inside = [p for p in points if a <= p['at'] < b and p['clock'] == SERVER]
    proven = overlap(a, b, ivs)
    if last_obs is None or a >= last_obs:
        lease = 'UNOBSERVED_AFTER_LAST_POINT' if proven < (b - a) else 'LEASE_PROVEN'
    elif proven >= (b - a) - 1e-6:
        lease = 'LEASE_PROVEN'
    elif proven > 0:
        lease = 'LEASE_PROVEN_PARTIAL'
    elif any((p['lease'] or {}).get('valid') is False for p in inside):
        lease = 'NO_LEASE_AT_POINTS'
    elif inside:
        lease = 'LEASE_STATE_NOT_IN_POINTS'
    else:
        lease = 'UNOBSERVED_GAP'
    s = {'start': a, 'end': b, 'seconds': round(b - a, 3),
         'boot': (cur or {}).get('boot', UNCOLLECTED), 'container_started': kst((cur or {}).get('at', UNCOLLECTED)),
         'image': (cur or {}).get('image', UNCOLLECTED), 'container_planned': (cur or {}).get('planned', UNCOLLECTED),
         'lease': lease, 'lease_proven_seconds': round(proven, 3),
         'points': len(inside), 'no_lease_points': sum(1 for p in inside if (p['lease'] or {}).get('valid') is False),
         'valid_points': sum(1 for p in inside if (p['lease'] or {}).get('valid') is True),
         'sources_seen': sorted({p['source'] for p in inside if p['source']}),
         'events': [{'at_kst': kst(e['at']), 'kind': e['kind']} for e in events if a <= e['at'] < b]}
    s['max_point_gap_seconds'] = gap(s, points)
    s['monitors'] = monitors_span(s, points)
    s['dyn94'] = orders_span(s, points, 'dyn94', None)
    s['live203'] = live_span(s, points)
    s['input_guard'] = guard_span(s, points)
    return s


def same_kind(x, y):
    return (x['lease'] == y['lease'] and x['boot'] == y['boot'] and x['container_started'] == y['container_started']
            and not y['events'] and x['lease'] != 'LEASE_PROVEN_PARTIAL')


def gap(s, points):
    ts_ = [s['start']] + [p['at'] for p in points if s['start'] <= p['at'] < s['end'] and p['clock'] == SERVER] + [s['end']]
    return round(max(b - a for a, b in zip(ts_, ts_[1:])), 3)


def monitors_span(s, points):
    """구간 안 관측의 감시(주/보조 PID·생존·manifest). 러너 생존은 따로 적고 감시 종료 판단에 쓰지 않는다."""
    seen = {}
    for p in points:
        m = p['monitor']
        if m and s['start'] <= p['at'] < s['end']:
            k = (m['primary_pid'], m['watchdog_pid'])
            x = seen.setdefault(k, {'primary_pid': k[0], 'watchdog_pid': k[1], 'phases': set(), 'primary_alive': set(),
                                    'watchdog_alive': set(), 'runner_alive': set(), 'manifest': set(), 'points': 0})
            x['phases'].add(m['phase'])
            x['primary_alive'].add(m['primary_alive'])
            x['watchdog_alive'].add(m['watchdog_alive'])
            x['runner_alive'].add(m['runner_alive'])
            if m['manifest']:
                x['manifest'].add(m['manifest'])
            x['points'] += 1
    out = []
    for x in seen.values():
        out.append({k: (sorted(UNCOLLECTED if i is None else str(i) for i in v) if isinstance(v, set) else v) for k, v in x.items()})
    return out or UNCOLLECTED


def orders_span(s, points, key, tl):
    ps = [p for p in points if s['start'] <= p['at'] < s['end'] and p[key] and p[key].get('orders') is not None]
    if not ps:
        return UNCOLLECTED
    epochs = sorted({str(p[key].get('started_epoch')) for p in ps if p[key].get('started_epoch') is not None})
    return {'started_epochs': epochs or [UNCOLLECTED], 'statuses': sorted({str(p[key].get('status')) for p in ps}),
            'lifetime_orders_first': ps[0][key]['orders'], 'lifetime_orders_last': ps[-1][key]['orders'],
            'first_at_kst': kst(ps[0]['at']), 'last_at_kst': kst(ps[-1]['at'])}


def live_span(s, points):
    ps = [p for p in points if s['start'] <= p['at'] < s['end'] and p['live203']]
    if not ps:
        return UNCOLLECTED
    return {'statuses': sorted({str(p['live203'].get('status')) for p in ps}),
            'lifetime_orders': sorted({p['live203'].get('orders') for p in ps if p['live203'].get('orders') is not None}) or [UNCOLLECTED],
            'points': len(ps)}


def guard_span(s, points):
    ps = [p for p in points if s['start'] <= p['at'] < s['end'] and p['input_guard']]
    if not ps:
        return UNCOLLECTED
    out = {}
    for p in ps:
        g = p['input_guard']
        out.setdefault(g['key'], {}).setdefault(str(g['status']), 0)
        out[g['key']][str(g['status'])] += 1
    return out


def totals(segs, points, w0, w1, last_obs, tl):
    sec = lambda f: round(sum(s['seconds'] for s in segs if f(s)), 3)
    d94 = [p for p in points if w0 <= p['at'] < w1 and p['clock'] == SERVER and p['dyn94'] and p['dyn94'].get('orders') is not None]
    epochs = sorted({str(p['dyn94'].get('started_epoch')) for p in d94 if p['dyn94'].get('started_epoch') is not None})
    if not d94:
        new_orders = UNCOLLECTED
    elif len(epochs) != 1:
        new_orders = UNCONFIRMED + ' — 관측 사이 started_epoch 가 바뀌었다'
    elif not tl.get('order_rows_retained_basis'):
        new_orders = UNCONFIRMED + ' — 주문 행 보존 근거 미기재'
    else:
        new_orders = {'between': [kst(d94[0]['at']), kst(d94[-1]['at'])],
                      'count': d94[-1]['dyn94']['orders'] - d94[0]['dyn94']['orders'],
                      'outside': '첫 관측 전·마지막 관측 뒤는 미수집'}
    pairs = {(p['monitor']['primary_pid'], p['monitor']['watchdog_pid']) for p in points
             if w0 <= p['at'] < w1 and p['clock'] == SERVER and p['monitor']}
    if len(epochs) == 1:
        continuity = {'started_epoch': epochs[0], 'started_kst': kst(float(epochs[0])), 'monitor_pairs_seen': len(pairs),
                      'class': 'SAME_EXECUTION' + ('_ACROSS_MONITORS(승계 — 새 세션·새 주문 아님)' if len(pairs) > 1 else '')}
    else:
        continuity = UNCONFIRMED if epochs else UNCOLLECTED
    return {'window_seconds': round(w1 - w0, 3), 'dyn94_execution': continuity, 'observed_until_kst': kst(last_obs) if last_obs else UNCOLLECTED,
            'lease_proven_seconds': round(sum(s['lease_proven_seconds'] for s in segs), 3),
            'no_lease_at_points_seconds': sec(lambda s: s['lease'] == 'NO_LEASE_AT_POINTS'),
            'unobserved_gap_seconds': sec(lambda s: s['lease'] == 'UNOBSERVED_GAP'),
            'after_last_point_seconds': sec(lambda s: s['lease'] == 'UNOBSERVED_AFTER_LAST_POINT'),
            'dyn94_started_epochs': epochs or UNCOLLECTED,
            'dyn94_new_order_rows': new_orders,
            'container_starts_in_window': sum(1 for p in container_starts([q for q in points if q['clock'] == SERVER]) if w0 <= p['at'] < w1),
            'note': '유효 운용은 임대 입증 구간만이다. 무임대 관측·관측 공백은 전략 무신호·결함으로 분류하지 않는다.'}


def needed(segs, tl):
    out = []
    for s in segs:
        if s['lease'] in ('UNOBSERVED_GAP', 'UNOBSERVED_AFTER_LAST_POINT', 'NO_LEASE_AT_POINTS', 'LEASE_PROVEN_PARTIAL'):
            out.append({'range_kst': [s['start_kst'] if 'start_kst' in s else kst(s['start']), kst(s['end'])], 'lease': s['lease'],
                        'need': tl.get('lease_log_hint', 'lease.jsonl(at, ok, first_grant, code) — 해당 구간 감시기 출력')})
    return out


def to_markdown(t):
    head = ('| 구간(KST) | 초 | 기동·boot·이미지 | 계획 재기동 | source(관측) | 감시 주/보조 PID·생존·manifest·러너 | 임대 | 입증 초 | 관측점(무임대/유효/전체)·최대 공백 '
            '| #94 started_epoch·상태·수명주문(처음→끝) | #203 상태·수명주문 | 입력 경보 | 사건 |\n|' + '---|' * 13)
    rows = []
    for s in t['segments']:
        mons = s['monitors']
        mon = UNCOLLECTED if not isinstance(mons, list) else '; '.join(
            '%s/%s 생존%s/%s 러너%s %s' % (m['primary_pid'], m['watchdog_pid'], ','.join(m['primary_alive']), ','.join(m['watchdog_alive']),
                                          ','.join(m['runner_alive']), (m['manifest'][0][:8] if m['manifest'] else 'manifest ' + UNCOLLECTED)) for m in mons)
        d = s['dyn94']
        dyn = UNCOLLECTED if not isinstance(d, dict) else '%s %s %s→%s' % (','.join(d['started_epochs']), ','.join(d['statuses']),
                                                                       d['lifetime_orders_first'], d['lifetime_orders_last'])
        l = s['live203']
        live = UNCOLLECTED if not isinstance(l, dict) else '%s 주문%s' % (','.join(l['statuses']), ','.join(map(str, l['lifetime_orders'])))
        g = s['input_guard']
        guard = UNCOLLECTED if not isinstance(g, dict) else '; '.join('%s %s' % (k, ' '.join('%s%d' % kv for kv in sorted(v.items()))) for k, v in g.items())
        boot = s['boot'][:8] if isinstance(s['boot'], str) and s['boot'] not in (UNCOLLECTED, UNCONFIRMED) else s['boot']
        img = s['image'][7:15] if isinstance(s['image'], str) and s['image'].startswith('sha256:') else s['image']
        rows.append('| %s ~ %s | %s | %s %s %s | %s | %s | %s | %s | %s | %d/%d/%d · %s초 | %s | %s | %s | %s |' % (
            s['start_kst'], s['end_kst'], s['seconds'], s['container_started'], boot, img, s['container_planned'],
            ','.join(x[:8] for x in s['sources_seen']) or UNCOLLECTED, mon, s['lease'], s['lease_proven_seconds'],
            s['no_lease_points'], s['valid_points'], s['points'], s['max_point_gap_seconds'], dyn, live, guard,
            ', '.join('%s %s' % (e['at_kst'], e['kind']) for e in s['events']) or '-'))
    tt = t['totals']
    lines = ['## 운용 구간 — %s (%s ~ %s)' % (t['target'], t['window'][0], t['window'][1]), '', head] + rows + [
        '', '- 임대 입증 합계 %s초 · 무임대 관측 구간 %s초 · 관측 공백 %s초 · 마지막 관측 뒤 %s초(관측 끝 %s)' % (
            tt['lease_proven_seconds'], tt['no_lease_at_points_seconds'], tt['unobserved_gap_seconds'], tt['after_last_point_seconds'],
            tt['observed_until_kst']),
        '- #94 실행: %s · 관측 사이 새 주문 행: %s' % (tt['dyn94_execution'], tt['dyn94_new_order_rows']),
        '- 창 안 backend 기동 %s회(Docker 자동 재시작 횟수와 무관)' % tt['container_starts_in_window'],
        '- 임대 입증 근거: ' + '; '.join('%s~%s boot %s %s' % (iv['start_kst'], iv['end_kst'], str(iv['boot'])[:8], ','.join(iv['basis']))
                                     for iv in t['lease_proven']),
        '- 시계 축 불명으로 입증에서 뺀 관측: %s' % (len(t['unclocked_points']) or '없음'),
        '- ' + tt['note'], '', '### 구간 원천 추가 필요', ''] + [
        '- %s ~ %s (%s): %s' % (n['range_kst'][0], n['range_kst'][1], n['lease'], n['need']) for n in t['needed']]
    return '\n'.join(lines) + '\n'
