#!/usr/bin/env python3
"""Deterministic market outcomes + 15m path replay for records.
Usage: compute_outcomes.py [annotations_glob]   default: annotations/batch*.json (all rounds)
Reads annotations/*.json (manual structured extraction), raw meta/transcripts, market/BTCUSDT_15m.csv.
Writes records.jsonl (records for videos in these annotations are replaced; others kept).

No-lookahead conventions:
- publish_spot_price = close of the last 15m candle fully closed at or before published_at_utc.
- Outcome windows use only candles with open_time >= published_at_utc (first candle strictly after publish).
- Horizon h: close = close of last candle with close_time <= published + h; window complete iff data covers published + h.
- MFE/MAE are relative to publish_spot_price (max high / min low over the window).
Path replay (per rule, windows 72h and 168h):
- trigger_type sweep_reclaim + numeric trigger_level: entry when a candle low < level and a later (or same) candle closes > level.
- trigger_type sweep_reject + numeric level: short entry when a candle high > level and a later/same candle closes < level.
- trigger_type break_below + numeric level: short entry on first close < level.
- otherwise, if a numeric entry_price exists: long entry on first touch (low<=entry if entry<=spot else high>=entry); short mirrored.
- else: unquantifiable.
- After entry: long -> target hit when high >= min(target_prices) (numeric targets only), invalidation when low <= invalidation_price.
            short -> target hit when low <= max(target_prices), invalidation when high >= invalidation_price.
  Same-candle ambiguity -> recorded as 'ambiguous_same_candle'. If neither target nor invalidation numeric -> entered_no_exit_levels.
"""
import sys, json, glob, csv, pathlib, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA_END_LIMIT = None

def iso(ms): return dt.datetime.fromtimestamp(ms/1000, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def pms(s): return int(dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp() * 1000)

def load_15m():
    rows = []
    for r in csv.DictReader(open(ROOT/'market/BTCUSDT_15m.csv')):
        rows.append((int(r['open_time_ms']), int(r['close_time_ms']), float(r['open']), float(r['high']), float(r['low']), float(r['close'])))
    return rows

def meta_for(vid):
    f = glob.glob(str(ROOT/f'raw/tiabtc/*/{vid}_meta.json'))
    return json.load(open(f[0])) if f else {}

def transcript_info(vid):
    f = glob.glob(str(ROOT/f'raw/tiabtc/*/{vid}_transcript.json'))
    if not f: return {'subtitle_source': 'none', 'subtitle_lang': None, 'transcript_fetched_via': None, 'transcript_segments': 0}
    t = json.load(open(f[0])); d = t.get('data', t)
    if t.get('fetched_via', '').startswith('tubealfred'):
        src = 'auto' if d.get('is_auto_generated') else 'manual'
    else:
        src = t.get('subtitle_source', 'none')
    return {'subtitle_source': src, 'subtitle_lang': d.get('language_code'), 'transcript_fetched_via': t.get('fetched_via'),
            'transcript_segments': len(d.get('transcript', [])), 'transcript_path': str(pathlib.Path(f[0]).relative_to(ROOT))}

def horizon(rows, pub, spot, hours, data_end):
    end = pub + hours * 3600000
    w = [r for r in rows if r[0] >= pub and r[1] <= end]
    complete = data_end >= end
    if not w:
        return {'close': None, 'pct_change': None, 'mfe_high': None, 'mfe_pct': None, 'mae_low': None, 'mae_pct': None, 'complete_window': complete}
    close = w[-1][5] if complete else None
    hi = max(r[3] for r in w); lo = min(r[4] for r in w)
    pct = lambda x: round((x / spot - 1) * 100, 3)
    return {'close': close, 'pct_change': pct(close) if close is not None else None,
            'mfe_high': hi, 'mfe_pct': pct(hi), 'mae_low': lo, 'mae_pct': pct(lo),
            'complete_window': complete, 'candles': len(w), 'partial_close': None if complete else w[-1][5]}

def side_of(direction):
    d = str(direction or '')
    if d.startswith('long') or d in ('多',): return 'long'
    if d.startswith('short'): return 'short'
    return None

def replay(rule, rows, pub, spot, hours, data_end):
    end = pub + hours * 3600000
    w = [r for r in rows if r[0] >= pub and r[1] <= end]
    res = {'window_hours': hours, 'complete_window': data_end >= end, 'status': None, 'side': None,
           'entry_rule': None, 'entry_hit_utc': None, 'target_hit_utc': None, 'invalidation_hit_utc': None, 'note': None}
    side = side_of(rule['expected_then'].get('direction'))
    tt = rule.get('trigger_type'); lvl = rule.get('trigger_level')
    et = rule['expected_then']
    entry_i = None
    if side and tt in ('sweep_reclaim', 'sweep_reject', 'break_below') and isinstance(lvl, (int, float)):
        res['entry_rule'] = f'{tt}@{lvl}'
        swept = False
        for i, r in enumerate(w):
            if tt == 'sweep_reclaim':
                if r[4] < lvl: swept = True
                if swept and r[5] > lvl: entry_i = i; break
            elif tt == 'sweep_reject':
                if r[3] > lvl: swept = True
                if swept and r[5] < lvl: entry_i = i; break
            else:
                if r[5] < lvl: entry_i = i; break
    elif side and isinstance(et.get('entry_price'), (int, float)):
        e = et['entry_price']; res['entry_rule'] = f'touch_entry@{e}'
        for i, r in enumerate(w):
            if side == 'long':
                if (e <= spot and r[4] <= e) or (e > spot and r[3] >= e): entry_i = i; break
            else:
                if (e >= spot and r[3] >= e) or (e < spot and r[4] <= e): entry_i = i; break
    else:
        res['status'] = 'unquantifiable'
        res['note'] = '方向不可交易' if not side else '触发位/入场价未在口播中给出具体数字（仅画面）'
        return res
    res['side'] = side
    if entry_i is None:
        res['status'] = 'not_triggered'; return res
    res['entry_hit_utc'] = iso(w[entry_i][1])  # entry confirmed at candle close
    tg = [x for x in (et.get('target_prices') or []) if isinstance(x, (int, float))]
    inv = et.get('invalidation_price') if isinstance(et.get('invalidation_price'), (int, float)) else None
    target = (min(tg) if side == 'long' else max(tg)) if tg else None
    res['target_used'] = target; res['invalidation_used'] = inv
    for r in w[entry_i + 1:]:
        t_hit = target is not None and ((side == 'long' and r[3] >= target) or (side == 'short' and r[4] <= target))
        i_hit = inv is not None and ((side == 'long' and r[4] <= inv) or (side == 'short' and r[3] >= inv))
        if t_hit and i_hit:
            res['status'] = 'ambiguous_same_candle'; res['target_hit_utc'] = res['invalidation_hit_utc'] = iso(r[1]); return res
        if t_hit: res['status'] = 'hit_target_first'; res['target_hit_utc'] = iso(r[1]); return res
        if i_hit: res['status'] = 'hit_invalidation_first'; res['invalidation_hit_utc'] = iso(r[1]); return res
    if target is None and inv is None:
        res['status'] = 'entered_no_exit_levels'; res['note'] = '已触发入场，但目标位与失效位均无口播数字，无法判定先盈/先损'
    else:
        res['status'] = 'expired_at_window'
    return res

def touched(rows, pub, level, data_end, spot):
    end = min(pub + 168 * 3600000, data_end)
    w = [r for r in rows if r[0] >= pub and r[1] <= end]
    for r in w:
        if r[4] <= level <= r[3]:
            return True, iso(r[0])
    return False, None

def collect_levels(a):
    out = []
    for grp, items in a['price_and_structure']['levels'].items():
        for it in items:
            if isinstance(it.get('price'), (int, float)):
                out.append((it['price'], f'{grp}:{it.get("label","")}'))
            elif isinstance(it.get('low'), (int, float)) and isinstance(it.get('high'), (int, float)):
                out.append((it['low'], f'{grp}:{it.get("label","")} (区间下沿)'))
                out.append((it['high'], f'{grp}:{it.get("label","")} (区间上沿)'))
    seen = {}
    for p, t in out: seen.setdefault(p, t)
    return sorted(seen.items())

def main():
    pattern = sys.argv[1] if len(sys.argv) > 1 else 'annotations/batch*.json'
    anns = []
    for f in sorted(glob.glob(str(ROOT/pattern))): anns += json.load(open(f))
    rows = load_15m(); data_end = rows[-1][1] + 1
    recs = []
    for a in anns:
        vid = a['video_id']; m = meta_for(vid); ti = transcript_info(vid)
        pub_s = m['published_at_utc']; pub = pms(pub_s)
        closed = [r for r in rows if r[1] < pub]
        spot = closed[-1][5]
        ref = a.get('video_reference_price')
        drift = round((spot / ref - 1) * 100, 3) if isinstance(ref, (int, float)) else None
        stale = False; reasons = []
        if drift is not None and abs(drift) > 1.5:
            stale = True; reasons.append(f'视频参考价与发布时现价偏差 {drift}% > 1.5%')
        # invalidation already breached before publish: only checkable for numeric invalidation with a side
        pre = [r for r in rows if pub - 6 * 3600000 <= r[0] and r[1] < pub]
        rules_out = []
        for r in a['logic_and_triggers']:
            rr = dict(r)
            rr['path_replay'] = {'72h': replay(r, rows, pub, spot, 72, data_end), '168h': replay(r, rows, pub, spot, 168, data_end)}
            rules_out.append(rr)
        klt = []
        for lvl, typ in collect_levels(a):
            t, when = touched(rows, pub, lvl, data_end, spot)
            klt.append({'level': lvl, 'type': typ, 'side_at_publish': 'above_spot' if lvl > spot else 'below_spot',
                        'touched_within_7d': t, 'first_touch_utc': when, 'complete_window': data_end >= pub + 168 * 3600000})
        lag_h = None
        rec = {
            'meta': {'video_id': vid, 'title': m.get('title'), 'url': m.get('url'), 'published_at_utc': pub_s,
                     'duration_sec': m.get('duration_sec'), 'is_btc_analysis': True, 'skip_reason': None,
                     **ti, 'needs_keyframe_check': a['needs_keyframe_check'], 'keyframe_timestamps_sec': a['keyframe_timestamps_sec'],
                     'keyframe_note': a.get('keyframe_note'), 'keyframes_extracted': False,
                     'spoken_date_note': a.get('spoken_date_note')},
            'freshness_check': {'video_reference_price': ref, 'reference_price_note': a.get('reference_price_note'),
                                'publish_spot_price': spot, 'publish_spot_rule': 'close of last 15m candle fully closed before published_at_utc',
                                'price_drift_pct': drift, 'stale_or_expired': stale,
                                'stale_reason': '; '.join(reasons) if reasons else (None if drift is not None else '视频未报当前参考价，无法计算偏差；无数字失效位可核对发布前是否已破')},
            'analysis_methods': a['analysis_methods'], 'market_structure': a['market_structure'], 'bias': a['bias'],
            'conviction_overall': a['conviction_overall'],
            'price_and_structure': a['price_and_structure'], 'structural_levels': a['structural_levels'],
            'price_action': a['price_action'],
            'logic_and_triggers': rules_out,
            'other_assets_mentioned': a.get('other_assets_mentioned', []),
            'market_outcome': {'publish_spot_price': spot, 'data_end_utc': iso(data_end - 1),
                               't1_24h': horizon(rows, pub, spot, 24, data_end), 't3_72h': horizon(rows, pub, spot, 72, data_end),
                               't7_168h': horizon(rows, pub, spot, 168, data_end),
                               'path_replay': [{'rule_id': r['rule_id'], **r['path_replay']} for r in rules_out],
                               'key_levels_touched': klt},
        }
        recs.append(rec)
    rp = ROOT/'records.jsonl'
    old = [json.loads(l) for l in open(rp) if l.strip()] if rp.exists() else []
    new_ids = {r['meta']['video_id'] for r in recs}
    merged = [r for r in old if r['meta']['video_id'] not in new_ids] + recs
    order = {v['video_id']: v['order'] for v in json.load(open(ROOT/'raw/tiabtc/index/channel_index.json'))}
    merged.sort(key=lambda r: order.get(r['meta']['video_id'], 10**6))
    with open(rp, 'w') as fh:
        for r in merged: fh.write(json.dumps(r, ensure_ascii=False) + '\n')
    print('records written', len(recs), 'total', len(merged))

if __name__ == '__main__': main()
