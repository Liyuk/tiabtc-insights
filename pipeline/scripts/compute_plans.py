#!/usr/bin/env python3
"""compute_plans.py : build trade_plans.jsonl from pilot20_plans_v2.py + every batchN_plans.py aggregator (batch2_plans.py, batch3_plans.py, ...; each aggregates batchN_plans/p*.py)
15m Binance BTCUSDT path replay starting at published_at_utc (no lookahead). Window = 7 days (168h)."""
import json, csv, sys, os, datetime as dt
from collections import defaultdict, OrderedDict
sys.path.insert(0, '/workspace/tiabtc-dataset/annotations_vision')
from pilot20_plans_v2 import PLANS as PILOT
import glob as _glob, importlib as _il
BATCHES = [('pilot', PILOT)]
for _f in sorted(_glob.glob(B0 + 'annotations_vision/batch*_plans.py')) if 'B0' in dir() else sorted(_glob.glob('/workspace/tiabtc-dataset/annotations_vision/batch*_plans.py')):
    _name = os.path.basename(_f)[:-3]
    BATCHES.append((_name.replace('_plans', ''), _il.import_module(_name).PLANS))
PLANS = []
BATCH_OF = {}
for _b, _ps in BATCHES:
    for _p in _ps:
        PLANS.append(_p); BATCH_OF[_p['video_id'] + '/' + _p['pid']] = _b
import os
B = '/workspace/tiabtc-dataset/'
Q = json.load(open(B+'annotations_vision/pilot20_quotes_located.json'))
for _qf in sorted(__import__('glob').glob(B+'annotations_vision/batch*_quotes_located.json')):
    Q.update(json.load(open(_qf)))
MS = 900_000
H = 3600_000
WIN_H = 168
FEE_NOTE = None

def pms(s):
    return int(dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()*1000)
def iso(ms):
    return dt.datetime.fromtimestamp(ms/1000, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

rows = []
for r in csv.DictReader(open(B+'market/BTCUSDT_15m.csv')):
    rows.append((int(r['open_time_ms']), float(r['open']), float(r['high']), float(r['low']), float(r['close'])))
rows.sort()
DATA_END = rows[-1][0] + MS

meta = {}
for l in open(B+'records.jsonl'):
    r = json.loads(l); m = r['meta']
    meta[m['video_id']] = dict(m, spot=r['freshness_check']['publish_spot_price'])

def after(pub, end):
    # candles fully after publication: open >= pub (publication inside a candle -> start from next candle open if pub not on boundary)
    start = pub if pub % MS == 0 else (pub // MS + 1) * MS
    return [x for x in rows if x[0] >= start and x[0] + MS <= end and x[0] + MS <= DATA_END]

def pre_candles(pub, n=8):
    return [x for x in rows if x[0] + MS <= pub][-n:]

def touch_time(cs, level, side):
    for c in cs:
        if side == 'up' and c[2] >= level: return c[0]
        if side == 'down' and c[3] <= level: return c[0]
    return None

def find_trigger(p, cs, spot, pre, tf=None):
    k = p['trigger_kind']; L = p['trigger_level']; z = p.get('trigger_zone')
    if not cs: return None, 'no_data'
    if k in ('sweep_reclaim', 'sweep_reject', 'close_above', 'close_below', 'touch_reject_short', 'sweep_only_then_up') and L is None and not z:
        return None, 'unquantifiable'
    if k == 'sweep_reclaim' and L is None and z:
        L = z[0]   # 区间型前低：以区间下沿作为被跌破/收回的线
        p = dict(p, trigger_level=L)
    if k == 'sweep_reclaim':
        swept = spot < L or any(c[4] < L for c in pre[-4:])
        sw_i = None
        for i, c in enumerate(cs):
            if c[3] < L: swept = True; sw_i = i if sw_i is None else sw_i
            if swept and c[4] > L:
                return dict(i=i, entry=c[4], sweep_from=sw_i if sw_i is not None else 0), 'triggered'
        return None, 'not_triggered'
    if k == 'sweep_reject':
        swept = spot > L
        sw_i = None
        for i, c in enumerate(cs):
            if c[2] > L: swept = True; sw_i = i if sw_i is None else sw_i
            if swept and c[4] < L:
                return dict(i=i, entry=c[4], sweep_from=sw_i if sw_i is not None else 0), 'triggered'
        return None, 'not_triggered'
    if k == 'close_above':
        if spot >= L: return None, 'already_above_at_publish'
        for i, c in enumerate(cs):
            if c[4] > L: return dict(i=i, entry=c[4], sweep_from=i), 'triggered'
        return None, 'not_triggered'
    if k == 'close_below':
        if spot <= L: return None, 'already_below_at_publish'
        for i, c in enumerate(cs):
            if c[4] < L: return dict(i=i, entry=c[4], sweep_from=i), 'triggered'
        return None, 'not_triggered'
    if k == 'touch_reject_short':
        lo = z[0] if z else L
        for i, c in enumerate(cs):
            if c[2] >= lo and c[4] < lo:
                return dict(i=i, entry=c[4], sweep_from=i), 'triggered'
            if c[4] >= lo and i+1 < len(cs):
                # closed above resistance -> wait for close back below
                for j in range(i+1, len(cs)):
                    if cs[j][4] < lo:
                        return dict(i=j, entry=cs[j][4], sweep_from=i), 'triggered'
                return None, 'not_triggered'
        return None, 'not_triggered'
    if k in ('zone_touch_long',):
        hi = z[1] if z else L
        lo = z[0] if z else L
        if spot <= hi: return None, 'already_in_zone_at_publish'
        for i, c in enumerate(cs):
            if c[3] <= hi:
                if tf == '15m':
                    for j in range(i, len(cs)):
                        if cs[j][4] < lo: return None, 'touched_but_broke_zone'
                        if cs[j][4] >= lo:
                            return dict(i=j, entry=cs[j][4], sweep_from=i), 'triggered'
                    return None, 'not_triggered'
                return dict(i=i, entry=hi if c[2] >= hi else c[4], sweep_from=i), 'triggered'
        return None, 'not_triggered'
    if k == 'sweep_only_then_up':
        for i, c in enumerate(cs):
            if c[3] < L: return dict(i=i, entry=c[4], sweep_from=i), 'triggered'
        return None, 'not_triggered'
    if k == 'range_edges':
        lo, hi = z
        for i, c in enumerate(cs):
            if c[2] >= hi:
                for j in range(i, len(cs)):
                    if cs[j][4] < hi: return dict(i=j, entry=cs[j][4], sweep_from=i, edge='upper'), 'triggered'
                return None, 'not_triggered'
            if c[3] <= lo:
                for j in range(i, len(cs)):
                    if cs[j][4] > lo: return dict(i=j, entry=cs[j][4], sweep_from=i, edge='lower'), 'triggered'
                return None, 'not_triggered'
        return None, 'not_triggered'
    # ---- batch2 trigger kinds: map onto the pilot mechanics (only when a level/zone is given)
    if k in ('break_below', 'breakdown_then_retest'):
        if L is None: return None, 'unquantifiable'
        return find_trigger(dict(p, trigger_kind='close_below'), cs, spot, pre, tf)
    if k == 'reclaim_above':
        if L is None: return None, 'unquantifiable'
        return find_trigger(dict(p, trigger_kind='close_above'), cs, spot, pre, tf)
    if k in ('daily_close_below', 'daily_close_above'):
        if L is None: return None, 'unquantifiable'
        below = k == 'daily_close_below'
        # UTC daily candles (00:00 close); only daily closes strictly after publish count
        days = {}
        for i, c in enumerate(cs):
            days[c[0] // (24*H)] = i
        for d in sorted(days):
            i = days[d]
            if (d + 1) * 24 * H <= pub: continue
            if (below and cs[i][4] < L) or ((not below) and cs[i][4] > L):
                return dict(i=i, entry=cs[i][4], sweep_from=i), 'triggered'
        return None, 'not_triggered'
    if k in ('pullback_to_level', 'pullback_hold', 'rebound_to_level', 'reach_level', 'reach_range_edge', 'retest_fail'):
        d = p['direction']
        if L is None and not z: return None, 'unquantifiable'
        if d in ('long', 'pullback_then_long', 'long_small'):
            hi = z[1] if z else L
            if spot <= hi: return None, 'already_in_zone_at_publish'
            for i, c in enumerate(cs):
                if c[3] <= hi: return dict(i=i, entry=hi if c[2] >= hi else c[4], sweep_from=i), 'triggered'
            return None, 'not_triggered'
        if d in ('short', 'short_bias', 'bearish_continuation', 'short_scenario', 'exit_short'):
            lo = z[0] if z else L
            if spot >= lo: return None, 'already_above_level_at_publish'
            for i, c in enumerate(cs):
                if c[2] >= lo:
                    # touch and close back below (rejection) within the touch candle or later
                    for j in range(i, len(cs)):
                        if cs[j][4] < lo: return dict(i=j, entry=cs[j][4], sweep_from=i), 'triggered'
                    return None, 'not_triggered'
            return None, 'not_triggered'
        return None, 'unquantifiable'
    if k in ('sweep_above',):
        if L is None: return None, 'unquantifiable'
        return find_trigger(dict(p, trigger_kind='sweep_reject'), cs, spot, pre, tf)
    if k == 'sweep':
        if L is None: return None, 'unquantifiable'
        if p['direction'] in ('long', 'long_small'):
            return find_trigger(dict(p, trigger_kind='sweep_only_then_up'), cs, spot, pre, tf)
        return None, 'unquantifiable'
    if k == 'hold_above':
        # 突破了没有跌回来: close above L, then the next 4 x 15m closes (1h) all stay above L
        if L is None: return None, 'unquantifiable'
        for i, c in enumerate(cs):
            if c[4] > L and (i == 0 or cs[i-1][4] <= L):
                nxt = cs[i+1:i+5]
                if len(nxt) < 4: break
                if all(x[4] > L for x in nxt):
                    j = i + 4
                    return dict(i=j, entry=cs[j][4], sweep_from=i), 'triggered'
        return None, 'not_triggered'
    if k == 'breakout_hold':
        if L is None: return None, 'unquantifiable'
        return find_trigger(dict(p, trigger_kind='hold_above'), cs, spot, pre, tf)
    return None, 'unquantifiable'

TRADE_DIR = {
 'long': 1, 'pullback_then_long': 1, 'long_small': 1, 'short': -1, 'short_bias': -1, 'short_scenario': -1, 'fade_edges': None,
}

def path_eval(cs, i, entry, side, stop, target, assumed=False):
    """walk from candle i+1 (entry at close of candle i; for limit entries at level inside candle i, from candle i+1 too - conservative)."""
    if stop is None and target is None: return dict(result='entered_no_exit_levels')
    for j in range(i if assumed else i+1, len(cs)):
        c = cs[j]
        hs = stop is not None and ((c[3] <= stop) if side == 1 else (c[2] >= stop))
        ht = target is not None and ((c[2] >= target) if side == 1 else (c[3] <= target))
        if hs and ht: return dict(result='ambiguous_same_candle', at=iso(c[0]))
        if ht: return dict(result='target_first', at=iso(c[0]))
        if hs: return dict(result='stop_first', at=iso(c[0]))
    if target is None: return dict(result='entered_no_target_not_stopped')
    if stop is None: return dict(result='target_not_reached_no_stop')
    return dict(result='neither')

def mfe_mae(cs, i, entry, side, hours=None, start_ms=None, assumed=False):
    seg = cs[i:] if assumed else cs[i+1:]
    if hours is not None:
        seg = [c for c in seg if c[0] < cs[i][0] + MS + hours*H]
    if not seg: return None, None
    if side == 1:
        return round((max(c[2] for c in seg)/entry-1)*100, 2), round((min(c[3] for c in seg)/entry-1)*100, 2)
    return round((1-min(c[3] for c in seg)/entry)*100, 2), round((1-max(c[2] for c in seg)/entry)*100, 2)

# levels he identified per video (for assumed target): collect trigger levels / targets / zone bounds of all plans in the video
FAM = json.load(open(B+'annotations_vision/playbook_families.json'))
FAMILY_OF = {}
for _fid, _f in FAM['families'].items():
    for _vt in _f['variants']: FAMILY_OF[_vt] = _fid

levels_by_video = defaultdict(set)
for p in PLANS:
    v = p['video_id']
    for x in (p['trigger_level'], p['target_price']):
        if x: levels_by_video[v].add(float(x))
    for x in (p.get('trigger_zone') or []): levels_by_video[v].add(float(x))
    ls = p['level_selection']
    if ls.get('price'): levels_by_video[v].add(float(ls['price']))
    for x in (ls.get('zone') or []): levels_by_video[v].add(float(x))
EXTRA_LEVELS = {  # levels visibly drawn / spoken in the video but not used as a plan trigger
 'BvTXZoX9uXk': [51100, 49000, 40769.5],
 'NNHo8ER3v6w': [47550, 48870],
 'tDNxi6LLqeE': [47540, 49000],
 '8uXNmjLIVtg': [44430, 46000, 48870, 49000],
 'Due33Vdc4fU': [47525, 44940],
 'EpF7X--bAxs': [47530],
 'rbq7D3gCN50': [47560],
 'APmstmbjdU4': [46000],
 'LI1-HBPYmnU': [40372],
}
for v, xs in EXTRA_LEVELS.items(): levels_by_video[v].update(xs)

WIDE_RULE = '宽止损：止损=触发结构（紧止损所依据的触发序列极值）之外、本视频中他标出的下一个结构位再外 0.1%；若外侧没有他标出的结构位则记 unquantifiable_wide_no_next_structure。入场与目标规则同紧止损（目标需 >=1R，否则固定 2R）。全部为 ASSUMED，与他本人价位分开。'

def side_of(p, trig):
    d = p['direction']
    if d in ('long', 'pullback_then_long', 'long_small'): return 1
    if d in ('short', 'short_bias', 'bearish_continuation', 'short_scenario'): return -1
    if d == 'fade_edges' and trig: return -1 if trig.get('edge') == 'upper' else 1
    return None

out = []
for p in PLANS:
    v = p['video_id']; m = meta[v]
    pub = pms(m['published_at_utc']); spot = m['spot']
    end = pub + WIN_H*H
    cs = after(pub, end)
    pre = pre_candles(pub)
    complete = DATA_END >= end
    q = Q.get(v+'/'+p['pid'], {})
    rec = OrderedDict()
    rec.update(plan_id=f"{v}-{p['pid']}", video_id=v, title=m.get('title'), url=m.get('url'),
               published_at_utc=m['published_at_utc'], publish_spot=spot,
               batch=BATCH_OF[v+'/'+p['pid']],
               timeframe=p['timeframe'], setup_id=p['setup_id'], playbook_type=p['playbook_type'],
               playbook_family=FAMILY_OF.get(p['playbook_type'], 'UNMAPPED'),
               direction=p['direction'], premise=p['premise'], level_selection=p['level_selection'],
               trigger=dict(kind=p['trigger_kind'], level=p['trigger_level'], zone=p.get('trigger_zone'), text=p['trigger_text']),
               entry=p['entry_text'],
               his_exit=dict(target_price=p['target_price'], target_text=p['target_text'], stop_price=p['stop_price'], stop_text=p['stop_text']),
               conviction=p['conviction'],
               quote=q.get('quote_exact', p['quote']), quote_ts_sec=q.get('ts', p['ts']),
               frames=['raw/tiabtc/keyframes/'+f for f in p['frames']],
               position_sizing='不记录（老板要求不管仓位）')
    # ---- market path after publish
    win = {}
    for hh in (24, 72, 168):
        seg = [c for c in cs if c[0] + MS <= pub + hh*H]
        if DATA_END < pub + hh*H or not seg:
            win[f'T+{hh//24}'] = None
        else:
            win[f'T+{hh//24}'] = dict(close=seg[-1][4], pct=round((seg[-1][4]/spot-1)*100, 2),
                                      high=max(c[2] for c in seg), low=min(c[3] for c in seg))
    lv = p['level_selection'].get('price') or p['trigger_level']
    if lv:
        side = 'up' if lv > spot else 'down'
        t = touch_time(cs, lv, side)
        win['level_touch'] = dict(level=lv, approach_from=side, touched_at_utc=iso(t) if t else None,
                                  hours_after_publish=round((t-pub)/H, 2) if t else None)
    rec['market_after_publish'] = win
    rec['window_complete_7d'] = complete
    rec['data_end_utc'] = iso(DATA_END)

    trig, st = find_trigger(p, cs, spot, pre, p['timeframe'])
    his = dict(status=st)
    side = side_of(p, trig)
    if p['trigger_kind'] == 'target_only':
        t = None
        if p['target_price']:
            s = 'up' if p['target_price'] > spot else 'down'
            t = touch_time(cs, p['target_price'], s)
        his = dict(status='target_reached' if t else ('target_not_reached' if complete else 'target_not_reached_window_incomplete'),
                   target_touched_at_utc=iso(t) if t else None, note='止盈/目标位，非入场计划')
        tp = p['target_price']
        if tp:
            d = p['direction']
            down = d in ('short', 'short_bias', 'short_management', 'down_target', 'bearish_continuation', 'exit_short', 'short_scenario')
            up = d in ('long', 'pullback_then_long', 'long_small', 'take_profit', 'exit_long')
            passed = (down and spot <= tp) or (up and spot >= tp)
            his['target_vs_publish'] = dict(target=tp, publish_spot=spot, already_passed_at_publish=bool(passed),
                                            intended_side='down' if down else ('up' if up else 'unknown'))
            if passed:
                his['status'] = 'target_already_passed_at_publish'
                his['note'] = '目标位在发布时已被价格越过（发布现价已在目标之外），属过期/已完成目标，不计为发布后到达'
    elif st == 'unquantifiable':
        his = dict(status='unquantifiable', note='触发条件依赖量能/盘口背离/形态/斜线/未报价位，无法用 K 线客观判定')
    elif trig is None:
        his = dict(status=st if complete or st.startswith('already') else st + '_window_incomplete')
    else:
        i = trig['i']; entry = trig['entry']
        his.update(triggered_at_utc=iso(cs[i][0] + MS), entry_price_proxy=round(entry, 2),
                   entry_proxy_note='触发 K 线收盘价（限价回踩类为触及价）')
        if side is None:
            his['status'] = 'triggered_direction_unclear'
        else:
            tp_eff = p['target_price']
            if tp_eff is not None and ((side == 1 and tp_eff <= entry) or (side == -1 and tp_eff >= entry)):
                his['target_stale'] = dict(target=tp_eff, entry_price_proxy=round(entry, 2), note='触发时目标已在入场价的反方向（已越过），不计为目标')
                tp_eff = None
            ev = path_eval(cs, i, entry, side, p['stop_price'], tp_eff)
            his['status'] = 'triggered_' + ev['result'] if ev['result'] != 'entered_no_exit_levels' else 'triggered_no_exit_levels_given'
            if his.get('target_stale') and ev['result'] == 'entered_no_exit_levels':
                his['status'] = 'triggered_target_stale_no_stop'
            if 'at' in ev: his['exit_event_at_utc'] = ev['at']
            f, a = mfe_mae(cs, i, entry, side)
            his['mfe_pct_to_7d'], his['mae_pct_to_7d'] = f, a
            for hh in (24, 72):
                f, a = mfe_mae(cs, i, entry, side, hh)
                his[f'mfe_pct_{hh}h'], his[f'mae_pct_{hh}h'] = f, a
    rec['outcome_his'] = his

    # ---- ASSUMED variant (uniform mechanical rule; separate from his levels)
    if p.get('retrospective'):
        his['retrospective'] = True
        his['note'] = p.get('retro_note')
    rec['retrospective'] = bool(p.get('retrospective'))
    assumed = None
    if trig is not None and trig['i'] + 1 < len(cs) and side is not None and p['trigger_kind'] not in ('target_only',):
        i = trig['i'] + 1
        entry = cs[i][1]  # 确认 K 线收盘后的下一根 15m 开盘价
        seg = cs[trig.get('sweep_from', trig['i']): i]
        ext = min(c[3] for c in seg) if side == 1 else max(c[2] for c in seg)
        buf = ext * 0.001
        stop_a = ext - buf if side == 1 else ext + buf
        R = abs(entry - stop_a)
        lv_all = sorted(levels_by_video[v])
        own = set(float(x) for x in (p.get('trigger_zone') or [])) | ({float(p['trigger_level'])} if p['trigger_level'] else set())
        if trig.get('edge') and p.get('trigger_zone'):
            own.add(float(p['trigger_zone'][1] if trig['edge']=='upper' else p['trigger_zone'][0]))
        # 跳过触发位本身及其区域边界，取入场价之外最近的、且距离 >= 1R 的结构位
        cand = [x for x in lv_all if not any(abs(x-o) <= o*0.003 for o in own) and (x > entry if side == 1 else x < entry) and abs(x-entry) >= R]
        nxt = (min(cand) if side == 1 else max(cand)) if cand else None
        if nxt is not None:
            target_a, tgt_src = nxt, 'next_identified_level_in_video'
        else:
            target_a, tgt_src = (entry + 2*R*side), 'fixed_2R'
        ev = path_eval(cs, i, entry, side, stop_a, target_a, True)
        res = ev['result']
        if res in ('neither',) and not complete: res = 'neither_window_incomplete'
        # R multiple
        rr = None
        if res == 'target_first': rr = round(abs(target_a-entry)/R, 2)
        elif res == 'stop_first': rr = -1.0
        elif res.startswith('neither'):
            last = cs[-1][4]; rr = round(side*(last-entry)/R, 2)
        assumed = dict(
            ASSUMED_rule='止损=触发序列(扫低/扫高至触发K线)极值外侧 0.1%；目标=本视频中他标出的、入场价之外最近的结构位(需 >=1R)，否则固定 2R；同一根 15m 同时触及记 ambiguous；窗口 7 天',
            side='long' if side == 1 else 'short', entry_price_proxy=round(entry, 2),
            assumed_stop=round(stop_a, 2), assumed_target=round(target_a, 2), assumed_target_source=tgt_src,
            risk_R_pct=round(R/entry*100, 3), entry_note='ASSUMED 入场 = 触发确认 K 线之后下一根 15m 的开盘价', result=res, at_utc=ev.get('at'), R_multiple=rr)
    rec['outcome_assumed_ASSUMED'] = assumed
    rec['outcome_assumed_tight_ASSUMED'] = assumed
    wide = None
    if assumed is not None:
        # WIDE: 止损放在触发结构之外、他在本视频里标出的下一个结构位的外侧 0.1%；没有这样的结构位则无法量化
        stop_t = assumed['assumed_stop']
        lv_all = sorted(levels_by_video[v])
        beyond = [x for x in lv_all if (x < stop_t if side == 1 else x > stop_t)]
        nxt_struct = (max(beyond) if side == 1 else min(beyond)) if beyond else None
        if nxt_struct is None:
            wide = dict(variant='wide', result='unquantifiable_wide_no_next_structure',
                        note='触发结构外侧没有他标出的下一个结构位', entry_price_proxy=assumed['entry_price_proxy'])
        else:
            stop_w = nxt_struct * (1 - 0.001) if side == 1 else nxt_struct * (1 + 0.001)
            Rw = abs(entry - stop_w)
            cand = [x for x in lv_all if not any(abs(x-o) <= o*0.003 for o in own) and (x > entry if side == 1 else x < entry) and abs(x-entry) >= Rw]
            nxt = (min(cand) if side == 1 else max(cand)) if cand else None
            if nxt is not None: target_w, src_w = nxt, 'next_identified_level_in_video'
            else: target_w, src_w = (entry + 2*Rw*side), 'fixed_2R'
            ev = path_eval(cs, i, entry, side, stop_w, target_w, True)
            res = ev['result']
            if res == 'neither' and not complete: res = 'neither_window_incomplete'
            rr = None
            if res == 'target_first': rr = round(abs(target_w-entry)/Rw, 2)
            elif res == 'stop_first': rr = -1.0
            elif res.startswith('neither'): rr = round(side*(cs[-1][4]-entry)/Rw, 2)
            wide = dict(variant='wide', side=assumed['side'], entry_price_proxy=assumed['entry_price_proxy'],
                        next_structure_beyond_trigger=nxt_struct, assumed_stop=round(stop_w, 2), assumed_target=round(target_w, 2),
                        assumed_target_source=src_w, risk_R_pct=round(Rw/entry*100, 3), result=res, at_utc=ev.get('at'), R_multiple=rr)
        wide['ASSUMED_rule'] = WIDE_RULE
    rec['outcome_assumed_wide_ASSUMED'] = wide
    out.append(rec)

with open(B+'trade_plans.jsonl', 'w') as f:
    for r in out: f.write(json.dumps(r, ensure_ascii=False) + '\n')
print(len(out), 'plans written; data_end', iso(DATA_END))
for r in out:
    a = r['outcome_assumed_ASSUMED']
    print(r['plan_id'], r['timeframe'], r['playbook_type'], '| his:', r['outcome_his']['status'],
          '| assumed:', (a['result'], a['assumed_stop'], a['assumed_target'], a['assumed_target_source'], a['R_multiple']) if a else None,
          '| 7d' if r['window_complete_7d'] else '| <7d')
