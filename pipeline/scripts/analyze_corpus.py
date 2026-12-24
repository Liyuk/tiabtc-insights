#!/usr/bin/env python3
"""@tiabtc 全量字幕 + 真实行情 语料分析（只读数据集，只写 reports/）。
样本：N=513 全部 BTC 视频字幕；N=145 records.jsonl 文字标注；N=60/220 trade_plans 截图计划。
行情对齐：发布前状态只用 published_at_utc 之前已收盘的 1h K 线；发布后走盘只用发布后开始的 K 线。
"""
import json, os, re, csv, glob, statistics as st, collections, bisect
from datetime import datetime, timezone, timedelta

ROOT = '/workspace/tiabtc-dataset'
OUT = f'{ROOT}/reports'

def to_pt(iso):
    d = datetime.fromisoformat(iso.replace('Z', '+00:00'))
    y = d.year
    def nth_sun(month, n):
        x = datetime(y, month, 1, tzinfo=timezone.utc)
        x += timedelta(days=(6 - x.weekday()) % 7)
        return x + timedelta(weeks=n - 1)
    dst = nth_sun(3, 2) + timedelta(hours=10) <= d < nth_sun(11, 1) + timedelta(hours=9)
    return d.astimezone(timezone(timedelta(hours=-7 if dst else -8)))

def epoch(iso):
    return datetime.fromisoformat(iso.replace('Z', '+00:00')).timestamp()

idx = json.load(open(f'{ROOT}/raw/tiabtc/index/channel_index_2y.json'))
vids = sorted([v for v in idx['videos'] if v['in_2y_window'] and v['is_btc_analysis']], key=lambda v: v['published_at_utc'])
metas = {}
for m in glob.glob(f'{ROOT}/raw/tiabtc/20??/*_meta.json'):
    d = json.load(open(m)); metas[d['video_id']] = d

def load_tx(vid):
    txt, ts = '', []
    for l in open(f'{ROOT}/raw/tiabtc/text/{vid}.txt').read().splitlines():
        m = re.match(r'\[([^\]]*\|)?(\d+)\] ?(.*)', l)
        if not m: continue
        txt += m.group(3)
    return txt

K = []
for r in csv.DictReader(open(f'{ROOT}/market/BTCUSDT_1h.csv')):
    K.append((int(r['open_time_ms']) / 1000, float(r['open']), float(r['high']), float(r['low']), float(r['close'])))
KT = [k[0] for k in K]
def close_at(t):
    i = bisect.bisect_right(KT, t - 3600) - 1
    return K[i][4] if i >= 0 else None
def window(t0, t1):
    a = bisect.bisect_left(KT, t0)
    b = bisect.bisect_right(KT, t1 - 3600)
    return K[a:b]
DATA_END = K[-1][0] + 3600

LEX = {
 'hedge': r'可能|好像|似乎|我會覺得|我覺得|應該|有一點|或許',
 'conditional_if': r'如果',
 'certainty': r'一定|肯定|必然|絕對|毫無疑問',
 'probability_word': r'概率',
 'subj_strength': r'強勢',
 'subj_weakness': r'頹勢|弱勢',
 'divergence': r'背離',
 'orderflow': r'盤口',
 'stoploss_all': r'止損',
 'stoploss_liquidity': r'(打掉|獵殺|拿掉|清掃|掃掉|打一下|掃除|清掉|收割).{0,6}止損|止損.{0,6}(打掉|被打|獵殺|流動性|給它打|拿掉|打一下)|(上方|下方|上面|下面|這一帶的|這邊的)(的)?止損',
 'stoploss_placement': r'止損(放|設|設定|位|點)|設定?.{0,4}止損|放.{0,4}止損|止損離場',
 'target_tp': r'止盈|目標',
 'position': r'倉位',
 'my_trade': r'我的.{0,6}倉位|我.{0,4}(開|平|止盈|持有).{0,8}倉位|我.{0,3}(平掉|止盈了|開了)',
 'liquidity': r'流動性',
 'retail': r'散戶',
 'chase': r'追多|追空',
 'trapped': r'被套|套牢',
 'mainforce': r'主力|莊家|做市商',
 'trap': r'陷阱|誘多|誘空|誘惑|迷惑',
 'knife_bottom': r'接飛刀|抄底|摸頂',
 'patience_rest': r'耐心|休息|少做|不做|按兵不動|觀望',
 'emotion': r'情緒|心態|貪婪|恐懼|FOMO|fomo|恐慌',
 'community': r'社群|discord|Discord|會員',
 'exchange_promo': r'交易所|注冊|註冊',
 'wrong_admit': r'打臉|過時|做錯|判斷錯|分析錯|出錯',
 'personal_life': r'睡覺|睡不著|感冒|生病|假期|放假|聖誕|春節|過年|度假|嗓子|旅行|旅遊|家人|老婆',
 'disclaimer_ref': r'僅供|參考',
 'yesterday_ref': r'昨天|前天',
 'yesterday_self': r'昨天(的)?(行情)?(更新|節目)?(中|裡|里)?(我|我們)|昨天我|昨天.{0,4}提醒',
 'range_mid': r'中間段|中間地帶',
 'sweep_reclaim': r'跌破.{0,6}收回|假跌破|破底翻',
 'fake_breakout': r'假突破',
 'fib': r'0\.618|0\.66|斐波那契|黃金分割',
 'volume_profile': r'POC|VAH|VAL|成交量分布',
 'gap': r'空缺|缺口',
 'funding': r'資金費率|資金费率',
}
LEXC = {k: re.compile(v) for k, v in LEX.items()}

rows = []
for v in vids:
    vid = v['video_id']
    txt = load_tx(vid)
    n = max(len(txt), 1)
    pub = v['published_at_utc']; t = epoch(pub)
    m = metas.get(vid, {})
    row = {'video_id': vid, 'title': v['title'], 'published_at_utc': pub,
           'published_pt': to_pt(pub).strftime('%Y-%m-%d %H:%M PT'),
           'duration_sec': v.get('duration_sec') or m.get('duration_sec'),
           'view_count': m.get('view_count'), 'chars': len(txt)}
    for k, c in LEXC.items():
        cnt = len(c.findall(txt))
        row[k] = cnt
        row[k + '_per1k'] = round(cnt * 1000 / n, 3)
    spot = close_at(t); row['spot_at_publish'] = spot
    for h in (24, 72):
        p = close_at(t - h * 3600)
        row[f'pre_{h}h_pct'] = round((spot / p - 1) * 100, 3) if p and spot else None
    w72 = window(t - 72 * 3600, t)
    if w72 and spot:
        hi = max(k[2] for k in w72); lo = min(k[3] for k in w72)
        row['pre_72h_range_pct'] = round((hi - lo) / spot * 100, 3)
    for h, lab in ((24, 'post_24h'), (72, 'post_72h'), (168, 'post_7d')):
        fut = window(t, t + h * 3600)
        if fut and spot and DATA_END >= t + h * 3600:
            row[f'{lab}_pct'] = round((fut[-1][4] / spot - 1) * 100, 3)
            row[f'{lab}_maxup_pct'] = round((max(k[2] for k in fut) / spot - 1) * 100, 3)
            row[f'{lab}_maxdn_pct'] = round((min(k[3] for k in fut) / spot - 1) * 100, 3)
        else:
            row[f'{lab}_pct'] = None
    rows.append(row)

for i, r in enumerate(rows):
    r['gap_hours_since_prev'] = round((epoch(r['published_at_utc']) - epoch(rows[i-1]['published_at_utc'])) / 3600, 2) if i else None
    r['after_weekend'] = bool(r['gap_hours_since_prev'] and r['gap_hours_since_prev'] > 48)

def regime(r):
    a, b = r['pre_24h_pct'], r['pre_72h_pct']
    if a is None: return 'unknown'
    if a <= -5 or (b is not None and b <= -5): return 'dump'
    if a >= 5 or (b is not None and b >= 5): return 'pump'
    if b is not None and abs(b) < 2 and (r.get('pre_72h_range_pct') or 99) < 5: return 'chop'
    return 'normal'
for r in rows: r['pre_regime'] = regime(r)

METRICS = ['duration_sec', 'chars', 'view_count', 'hedge_per1k', 'conditional_if_per1k', 'certainty_per1k',
           'subj_strength_per1k', 'subj_weakness_per1k', 'divergence_per1k', 'stoploss_all_per1k', 'target_tp_per1k',
           'patience_rest_per1k', 'emotion_per1k', 'yesterday_self_per1k', 'liquidity_per1k', 'chase_per1k', 'range_mid_per1k']

def summarize(group):
    out = {'n': len(group)}
    for mname in METRICS:
        vals = [g[mname] for g in group if g.get(mname) is not None]
        out[mname + '_mean'] = round(st.mean(vals), 2) if vals else None
        out[mname + '_median'] = round(st.median(vals), 2) if vals else None
    return out

by_regime = {k: summarize([r for r in rows if r['pre_regime'] == k]) for k in ['dump', 'pump', 'chop', 'normal']}

recs = {}
for l in open(f'{ROOT}/records.jsonl'):
    d = json.loads(l); recs[d['meta']['video_id']] = d
def bias_dir(b):
    b = b or ''
    bull = len(re.findall(r'偏多|優先考慮做多|优先考虑做多|看漲|看涨|繼續上|继续上|偏樂觀|偏乐观', b))
    bear = len(re.findall(r'偏空|偏弱|看跌|繼續跌|继续跌|繼續下跌|继续下跌|往下|下探|再跌', b))
    if bull and not bear: return 'bull'
    if bear and not bull: return 'bear'
    if bull and bear: return 'mixed'
    return 'neutral'
bias_stats = collections.Counter()
prev_outcome_groups = collections.defaultdict(list)
rowmap = {r['video_id']: r for r in rows}
order = [r['video_id'] for r in rows]
prev_pairs = []
for i in range(1, len(order)):
    pv, cv = order[i-1], order[i]
    if pv in recs:
        d = bias_dir(recs[pv]['bias']); bias_stats[d] += 1
        mv = rowmap[pv].get('post_24h_pct')
        if d in ('bull', 'bear') and mv is not None:
            ok = (mv > 0) if d == 'bull' else (mv < 0)
            prev_outcome_groups['prev_worked' if ok else 'prev_failed'].append(rowmap[cv])
            prev_pairs.append({'prev': pv, 'prev_bias_dir': d, 'prev_post_24h_pct': mv, 'worked': ok, 'next': cv})
prev_outcome = {k: summarize(v) for k, v in prev_outcome_groups.items()}
conv = collections.Counter(r['conviction_overall'] for r in recs.values())
rec_regime = collections.Counter((rowmap[v]['pre_regime'], recs[v]['conviction_overall']) for v in recs if v in rowmap)

tp = [json.loads(l) for l in open(f'{ROOT}/trade_plans.jsonl')]
ps = json.load(open(f'{ROOT}/playbook_stats.json'))
tp_videos = sorted(set(p['video_id'] for p in tp))
stops = sum(1 for p in tp if p.get('his_exit', {}).get('stop_price') is not None)
targets = sum(1 for p in tp if p.get('his_exit', {}).get('target_price') is not None)
src = collections.Counter(p.get('level_selection', {}).get('price_source') for p in tp)
dirs = collections.Counter(p.get('direction') for p in tp)
tfs = collections.Counter(p.get('timeframe') for p in tp)
plans_per_video = collections.Counter(p['video_id'] for p in tp)
multi_tf_videos = sum(1 for v in tp_videos if len(set(p['timeframe'] for p in tp if p['video_id'] == v)) > 1)
both_dir_videos = sum(1 for v in tp_videos if len(set(p['direction'] for p in tp if p['video_id'] == v and p['direction'] in ('long', 'short'))) > 1)

def total(k):
    return sum(r[k] for r in rows), sum(1 for r in rows if r[k] > 0)
lex_totals = {k: {'hits': total(k)[0], 'videos': total(k)[1], 'videos_pct': round(100 * total(k)[1] / len(rows), 1), 'per_video_mean': round(total(k)[0] / len(rows), 2)} for k in LEX}

monthly = collections.OrderedDict()
for r in rows:
    monthly.setdefault(r['published_at_utc'][:7], []).append(r)
monthly_stats = collections.OrderedDict((mo, {'n': len(g), 'btc_first_spot': g[0]['spot_at_publish'], 'btc_last_spot': g[-1]['spot_at_publish'],
    'duration_median': st.median([x['duration_sec'] for x in g]),
    'hedge_per1k': round(st.mean(x['hedge_per1k'] for x in g), 2),
    'certainty_per1k': round(st.mean(x['certainty_per1k'] for x in g), 2),
    'patience_rest_per1k': round(st.mean(x['patience_rest_per1k'] for x in g), 2),
    'views_median': st.median([x['view_count'] for x in g if x['view_count']]) if any(x['view_count'] for x in g) else None}) for mo, g in monthly.items())

# 相关性：发布前 24h 涨跌 vs 语言指标（Spearman 简化：用秩相关）
def spearman(xs, ys):
    def rank(a):
        o = sorted(range(len(a)), key=lambda i: a[i]); rk = [0]*len(a); i = 0
        while i < len(a):
            j = i
            while j + 1 < len(a) and a[o[j+1]] == a[o[i]]: j += 1
            for k in range(i, j+1): rk[o[k]] = (i + j) / 2
            i = j + 1
        return rk
    rx, ry = rank(xs), rank(ys)
    mx, my = st.mean(rx), st.mean(ry)
    num = sum((a-mx)*(b-my) for a, b in zip(rx, ry))
    den = (sum((a-mx)**2 for a in rx) * sum((b-my)**2 for b in ry)) ** 0.5
    return round(num / den, 3) if den else None
corr = {}
for mname in ['duration_sec', 'hedge_per1k', 'certainty_per1k', 'patience_rest_per1k', 'subj_strength_per1k', 'subj_weakness_per1k', 'view_count']:
    pairs = [(r['pre_24h_pct'], r[mname]) for r in rows if r['pre_24h_pct'] is not None and r[mname] is not None]
    corr['pre24h_vs_' + mname] = spearman([p[0] for p in pairs], [p[1] for p in pairs])
pairs = [(abs(r['pre_24h_pct']), r['duration_sec']) for r in rows if r['pre_24h_pct'] is not None]
corr['abs_pre24h_vs_duration'] = spearman([p[0] for p in pairs], [p[1] for p in pairs])
pairs = [(abs(r['pre_24h_pct']), r['view_count']) for r in rows if r['pre_24h_pct'] is not None and r['view_count']]
corr['abs_pre24h_vs_views'] = spearman([p[0] for p in pairs], [p[1] for p in pairs])

summary = {
 'n_videos': len(rows),
 'range_utc': [rows[0]['published_at_utc'], rows[-1]['published_at_utc']],
 'range_pt': [rows[0]['published_pt'], rows[-1]['published_pt']],
 'lexicon': LEX,
 'lex_totals': lex_totals,
 'duration': {'median': st.median(r['duration_sec'] for r in rows), 'mean': round(st.mean(r['duration_sec'] for r in rows), 1),
              'min': min(r['duration_sec'] for r in rows), 'max': max(r['duration_sec'] for r in rows)},
 'chars': {'median': st.median(r['chars'] for r in rows), 'mean': round(st.mean(r['chars'] for r in rows))},
 'publish_utc_hour': dict(sorted(collections.Counter(int(r['published_at_utc'][11:13]) for r in rows).items())),
 'gap_hours': {'median': st.median(r['gap_hours_since_prev'] for r in rows[1:]), 'after_weekend_videos': sum(r['after_weekend'] for r in rows)},
 'regime_rule': 'dump: 发布前24h或72h涨跌<=-5%；pump: >=+5%；chop: |72h涨跌|<2% 且 72h高低振幅<5%；其余 normal。均只用发布前已收盘1h K线。',
 'by_regime': by_regime,
 'weekend_vs_weekday': {'after_weekend': summarize([r for r in rows if r['after_weekend']]), 'other': summarize([r for r in rows if not r['after_weekend']])},
 'spearman': corr,
 'records_145': {'n': len(recs), 'conviction': dict(conv), 'bias_dir_rule': '按 bias 文本关键词粗分 bull/bear/mixed/neutral（自动规则，仅作参考）', 'prev_bias_dir': dict(bias_stats),
                 'regime_x_conviction': {f'{a}|{b}': c for (a, b), c in rec_regime.items()}},
 'prev_view_outcome_next_video': prev_outcome,
 'prev_view_pairs': prev_pairs,
 'trade_plans_60': {'videos': len(tp_videos), 'plans': len(tp), 'his_stop_price_given': stops, 'his_target_price_given': targets,
                    'price_source': dict(src), 'directions': dict(dirs), 'timeframes': dict(tfs),
                    'plans_per_video_mean': round(len(tp) / len(tp_videos), 2),
                    'plans_per_video_dist': dict(sorted(collections.Counter(plans_per_video.values()).items())),
                    'videos_multi_timeframe': multi_tf_videos, 'videos_with_both_long_and_short': both_dir_videos,
                    'stats_overall': {k: v for k, v in ps['overall'].items() if k != 'videos'},
                    'by_family': {f: {'plans_raw': v['plans_raw'], 'setups_dedup': v['setups_dedup'], 'timeframes': v['timeframes'],
                                      'his_dedup': v.get('his_dedup'), 'assumed_tight_dedup': v.get('assumed_tight_dedup'),
                                      'assumed_wide_dedup': v.get('assumed_wide_dedup')} for f, v in ps['by_family'].items()}},
 'monthly': monthly_stats,
}
json.dump(rows, open(f'{OUT}/corpus_video_metrics.json', 'w'), ensure_ascii=False, indent=1)
json.dump(summary, open(f'{OUT}/corpus_summary.json', 'w'), ensure_ascii=False, indent=1)
print('ok', len(rows))
