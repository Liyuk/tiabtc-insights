(function () {
  "use strict";

  var FAMILY_ZH = {
    F1: "F1（跌破收回做多）",
    F2: "F2（回踩支撑做多）",
    F3: "F3（站回关键位做多）",
    F4: "F4（阻力受阻做空）",
    F5: "F5（区间高抛低吸）",
    F6: "F6（跌破延续做空）",
    F7: "F7（出场/止盈管理）",
    F8: "F8（宏观偏向与不做过滤）",
    F9: "F9（突破顺势做多）",
    F10: "F10（扫低收回后的后续预期）"
  };
  var FAMILY_MEANING = {
    F1: "跌破收回做多",
    F2: "回踩支撑做多",
    F3: "站回关键位做多",
    F4: "阻力受阻做空",
    F5: "区间高抛低吸",
    F6: "跌破延续做空",
    F7: "出场/止盈管理",
    F8: "宏观偏向与不做过滤",
    F9: "突破顺势做多",
    F10: "扫低收回后的后续预期"
  };
  var FAMILY_ORDER = ["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8", "F9", "F10"];

  var PAGE_SIZE = 80;
  var state = {
    tf: "1h",
    year: "all",
    family: "all",
    repOnly: false,
    abOnly: false,
    f8Only: false,
    overlayBt: false,
    result: "all",
    q: "",
    page: 0,
    shown: PAGE_SIZE,
    selectedId: null,
    overlayVideo: false,
    tier: "tier1",
    catalogQ: "",
    assetQ: ""
  };

  var candles = { "1d": [], "4h": [], "1h": [] };
  var plans = [];
  var catalog = null;
  var chart = null;
  var series = null;
  var priceLines = [];
  var filtered = [];

  function $(id) { return document.getElementById(id); }

  function familyLabel(code, zh) {
    if (zh) return zh;
    return FAMILY_ZH[code] || code;
  }

  function isLongDir(d) {
    return d === "long" || d === "long_bias" || d === "long_small" || d === "pullback_then_long";
  }
  function isShortDir(d) {
    return d === "short" || d === "short_bias" || d === "short_scenario" || d === "bearish_continuation" || d === "down_target";
  }
  function isAB(g) { return g === "A" || g === "B1" || g === "B2"; }
  function alignedF8(p) {
    if (p.macro_bias === "long" && isLongDir(p.dir)) return true;
    if (p.macro_bias === "short" && isShortDir(p.dir)) return true;
    return false;
  }
  function btTriggered(p) { return p.bt && p.bt.triggered; }
  function resultOf(p) {
    if (!p.bt) return "nobt";
    if (!p.bt.triggered) return "untrig";
    if (p.bt.net_r > 0) return "win";
    return "loss";
  }
  function hasTrig(p) { return p.trig !== null && p.trig !== undefined && p.trig !== ""; }
  function hasMacro(p) { return !!(p.macro_bias); }

  function fmtPx(x) {
    if (x === null || x === undefined || x === "") return "—";
    return Number(x).toLocaleString("en-US", { maximumFractionDigits: 1 });
  }
  function fmtR(x) {
    if (x === null || x === undefined) return "—";
    var n = Number(x);
    return (n > 0 ? "+" : "") + n.toFixed(3) + "R";
  }
  function fmtPct(n, d) {
    if (!d) return "—";
    return ((n / d) * 100).toFixed(1) + "%";
  }
  function pad2(n) { return (n < 10 ? "0" : "") + n; }
  function fmtMMSS(sec) {
    sec = Math.max(0, parseInt(sec, 10) || 0);
    var m = Math.floor(sec / 60);
    var s = sec % 60;
    return pad2(m) + ":" + pad2(s);
  }
  function ytJump(p) {
    return p.url + "?t=" + (p.ts_sec || 0) + "s";
  }
  function biasZh(b) {
    if (b === "long") return "偏多";
    if (b === "short") return "偏空";
    if (b === "both") return "双向";
    if (b === "neutral") return "中性";
    return b || "—";
  }
  function sourceZh(s) {
    var map = {
      f8_plan: "F8（宏观偏向与不做过滤）计划",
      grok_patch: "宏观精补",
      plan_consensus: "同视频计划共识",
      records_bias: "视频记录偏向",
      none: "无"
    };
    return map[s] || s || "—";
  }
  function reasonZh(r) {
    var map = {
      tp: "止盈",
      sl: "止损",
      time: "到期平仓",
      no_trigger: "7 日内未触发",
      skip_far: "开盘已远离触发价",
      no_bars: "后续 K 线不足",
      bad_sweep: "扫损幅度无效",
      no_hold_bars: "持仓窗口不足"
    };
    return map[r] || r || "—";
  }

  function loadJSON(path) {
    return fetch(path).then(function (r) {
      if (!r.ok) throw new Error("无法加载 " + path);
      return r.json();
    });
  }

  function toChartData(rows) {
    return rows.map(function (r) {
      return { time: r[0], open: r[1], high: r[2], low: r[3], close: r[4] };
    });
  }

  function candleIndexAt(rows, ts) {
    var lo = 0, hi = rows.length - 1, ans = 0;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (rows[mid][0] <= ts) { ans = mid; lo = mid + 1; }
      else hi = mid - 1;
    }
    return ans;
  }

  function applyFilters() {
    var q = state.q.trim().toLowerCase();
    filtered = plans.filter(function (p) {
      if (state.year !== "all" && String(p.date || "").slice(0, 4) !== state.year) return false;
      if (state.family !== "all" && p.family !== state.family) return false;
      if (state.repOnly && !p.rep) return false;
      if (state.abOnly && !(isAB(p.grade) && p.trig && (p.family === "F1" || p.family === "F4") && !p.is_tp_only)) return false;
      if (state.f8Only && !alignedF8(p)) return false;
      if (state.overlayBt && state.result !== "all" && resultOf(p) !== state.result) return false;
      if (q) {
        var blob = [
          p.video_id, p.chrono_id, p.plan_id, p.structure, p.title,
          p.trig, p.his_sl, p.his_tp, p.family_zh
        ].join(" ").toLowerCase();
        if (blob.indexOf(q) === -1) return false;
      }
      return true;
    });
    if (state.page < 0) state.page = 0;
    var maxPage = Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1);
    if (state.page > maxPage) state.page = maxPage;
    if (state.shown < PAGE_SIZE) state.shown = PAGE_SIZE;
    renderKPIs();
    renderList();
    if (state.selectedId) {
      var still = filtered.some(function (p) { return p.plan_id === state.selectedId; });
      if (!still && filtered.length) selectPlan(filtered[0].plan_id, false);
      else if (still) {
        renderDetail(findPlan(state.selectedId));
        drawPlan(findPlan(state.selectedId));
      }
    } else if (filtered.length) {
      selectPlan(filtered[0].plan_id, false);
    } else {
      $("planDetail").className = "detail empty";
      $("planDetail").textContent = "当前筛选无计划。";
      clearOverlays();
    }
  }

  function renderKPIs() {
    var n = filtered.length;
    var videos = {};
    var trigN = 0;
    var macroN = 0;
    var btTrig = 0, wins = 0, sumR = 0, nR = 0;
    filtered.forEach(function (p) {
      videos[p.chrono_id] = true;
      if (hasTrig(p)) trigN += 1;
      if (hasMacro(p)) macroN += 1;
      if (btTriggered(p)) {
        btTrig += 1;
        nR += 1;
        sumR += Number(p.bt.net_r) || 0;
        if (p.bt.net_r > 0) wins += 1;
      }
    });
    var videoN = Object.keys(videos).length;
    $("kpiN").textContent = String(n);
    $("kpiVideos").textContent = String(videoN);
    $("kpiTrigPx").textContent = trigN + "（" + fmtPct(trigN, n) + "）";
    $("kpiMacro").textContent = macroN + "（" + fmtPct(macroN, n) + "）";
    $("kpiBtTrig").textContent = String(btTrig);
    $("kpiBtWR").textContent = nR ? ((wins / nR) * 100).toFixed(1) + "%" : "—";
    $("kpiBtR").textContent = nR ? fmtR(sumR / nR) : "—";
    var showBt = state.overlayBt;
    $("kpiBtTrigWrap").hidden = !showBt;
    $("kpiBtWRWrap").hidden = !showBt;
    $("kpiBtRWrap").hidden = !showBt;
    $("kpiNote").textContent = showBt
      ? "已叠加 1H 机械口径参考回测统计。该口径仅覆盖可执行 F1（跌破收回做多）/ F4（阻力受阻做空）A/B 计划，固定 2R，含手续费与资金费率；属于可选参考，非原视频观点。"
      : "默认仅展示清洗后的计划点位、发布时刻与原话止损/目标（如有）。勾选「叠加 1H 机械口径参考回测」后才显示机械回测统计。";
  }

  function pageSlice() {
    var start = state.page * PAGE_SIZE;
    var end = Math.min(filtered.length, start + state.shown);
    return { start: start, end: end, rows: filtered.slice(start, end) };
  }

  function renderList() {
    var box = $("planList");
    var sl = pageSlice();
    $("pageInfo").textContent = filtered.length
      ? (sl.start + 1) + "–" + sl.end + " / " + filtered.length
      : "0 / 0";
    var html = sl.rows.map(function (p) {
      var badge, cls;
      if (state.overlayBt) {
        var st = resultOf(p);
        badge = st === "win" ? "盈利" : st === "loss" ? "亏损" : st === "untrig" ? "未触发" : "非回测";
        cls = st === "win" ? "win" : st === "loss" ? "loss" : "flat";
      } else {
        badge = p.rep ? "去重代表" : "重复计划";
        cls = p.rep ? "rep" : "flat";
      }
      var active = p.plan_id === state.selectedId ? " active" : "";
      return (
        '<button class="plan-item' + active + '" data-id="' + p.plan_id + '">' +
          '<div class="row1"><span>' + p.chrono_id + " · " + p.plan_id + '</span><span class="badge ' + cls + '">' + badge + "</span></div>" +
          '<div class="row1"><span>' + familyLabel(p.family, p.family_zh) + "</span><span>" + (p.grade || "") + (p.trig ? " · " + fmtPx(p.trig) : "") + "</span></div>" +
          '<div class="ttl">' + escapeHtml(p.title) + "</div>" +
        "</button>"
      );
    }).join("");
    box.innerHTML = html || '<div class="detail empty">无匹配计划</div>';
  }

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, function (c) {
      return ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c];
    });
  }

  function findPlan(id) {
    for (var i = 0; i < plans.length; i++) if (plans[i].plan_id === id) return plans[i];
    return null;
  }

  function selectPlan(id, scrollList) {
    state.selectedId = id;
    var p = findPlan(id);
    renderList();
    renderDetail(p);
    drawPlan(p);
    if (scrollList) {
      var el = document.querySelector('.plan-item[data-id="' + id + '"]');
      if (el) el.scrollIntoView({ block: "nearest" });
    }
  }

  function renderDetail(p) {
    var box = $("planDetail");
    if (!p) {
      box.className = "detail empty";
      box.textContent = "未选中计划。";
      return;
    }
    box.className = "detail";
    var btHtml;
    if (!p.bt) {
      btHtml = "<div class='bt-box'>本计划不属于可执行 F1（跌破收回做多）/ F4（阻力受阻做空）A/B 回测样本。</div>";
    } else if (!p.bt.triggered) {
      btHtml = "<div class='bt-box'>1H 机械口径参考回测：未触发<br>原因：" + escapeHtml(reasonZh(p.bt.reason)) + "</div>";
    } else {
      btHtml =
        "<div class='bt-box'>" +
          "<div>1H 机械口径参考回测：已触发</div>" +
          "<div>入场 " + fmtPx(p.bt.entry) + " · 止损 " + fmtPx(p.bt.sl) + " · 止盈 " + fmtPx(p.bt.tp) + "</div>" +
          "<div>离场 " + fmtPx(p.bt.exit) + " · " + escapeHtml(reasonZh(p.bt.reason)) + " · 净 R " + fmtR(p.bt.net_r) + "</div>" +
        "</div>";
    }
    box.innerHTML =
      "<h3>" + escapeHtml(p.chrono_id + " · " + p.plan_id) + "</h3>" +
      "<div>" + escapeHtml(p.title) + "</div>" +
      "<div><a class='yt-btn' target='_blank' rel='noopener noreferrer' href='" + ytJump(p) + "'>↗ 打开原视频 " + fmtMMSS(p.ts_sec) + "</a></div>" +
      "<div class='kv'>" +
        "<span>视频编号</span><div>" + escapeHtml(p.chrono_id) + " · " + escapeHtml(p.video_id) + "</div>" +
        "<span>日期</span><div>" + escapeHtml(p.date) + "</div>" +
        "<span>策略家族</span><div>" + escapeHtml(familyLabel(p.family, p.family_zh)) + "</div>" +
        "<span>结构位</span><div>" + escapeHtml(p.structure || "—") + "</div>" +
        "<span>清洗状态</span><div>" + (p.rep ? "去重代表" : "重复计划") + " · " + (p.is_tp_only ? "纯止盈项" : "非纯止盈项") + "</div>" +
        "<span>触发价</span><div>" + fmtPx(p.trig) + "</div>" +
        "<span>原话止损/目标</span><div>" + fmtPx(p.his_sl) + " / " + fmtPx(p.his_tp) + "</div>" +
        "<span>当日 F8（宏观偏向与不做过滤）</span><div>" + escapeHtml(biasZh(p.macro_bias)) + " · 来源 " + escapeHtml(sourceZh(p.bias_source)) + "</div>" +
        "<span>类型/方向</span><div>" + escapeHtml(p.playbook_type || "—") + " · " + escapeHtml(p.dir) + " · 等级 " + escapeHtml(p.grade) + "</div>" +
      "</div>" +
      "<label class='overlay-row chk'><input type='checkbox' id='chkOverlay'" + (state.overlayVideo ? " checked" : "") + " /> 叠加同视频全部计划</label>" +
      "<details class='bt-details'>" +
        "<summary>1H 机械口径参考回测（可选参考，非原视频观点）</summary>" +
        btHtml +
      "</details>";
    var ov = $("chkOverlay");
    if (ov) {
      ov.addEventListener("change", function () {
        state.overlayVideo = ov.checked;
        drawPlan(p);
      });
    }
  }

  function clearOverlays() {
    if (!series) return;
    priceLines.forEach(function (ln) {
      try { series.removePriceLine(ln); } catch (e) {}
    });
    priceLines = [];
    series.setMarkers([]);
  }

  function addLine(price, color, style, title) {
    if (price === null || price === undefined || !series) return;
    var ln = series.createPriceLine({
      price: Number(price),
      color: color,
      lineWidth: 1,
      lineStyle: style,
      axisLabelVisible: true,
      title: title
    });
    priceLines.push(ln);
  }

  function triggerColor(p) {
    if (p.family === "F8" || p.dir === "no_trade" || p.dir === "neutral" || p.dir === "none") return "#8b95a5";
    if (isShortDir(p.dir) || p.family === "F4" || p.family === "F6") return "#ef5350";
    if (isLongDir(p.dir) || p.family === "F1" || p.family === "F2" || p.family === "F3" || p.family === "F9") return "#26a69a";
    return "#8b95a5";
  }

  function drawPlan(p) {
    if (!series || !p) return;
    clearOverlays();
    var rows = candles[state.tf];
    if (!rows.length) return;
    $("chart").setAttribute("data-bt-overlay", state.overlayBt ? "on" : "off");
    $("chartHint").textContent = state.overlayBt
      ? "已叠加 1H 机械回测止损/止盈虚线与入场/离场标记（可选参考）"
      : "清洗数据：发布时刻 · 触发水平线 · 原话止损/目标（如有）";

    if (p.trig) addLine(p.trig, triggerColor(p), LightweightCharts.LineStyle.Solid, "触发");
    if (p.his_sl) addLine(p.his_sl, "#ef5350", LightweightCharts.LineStyle.Dashed, "原止损");
    if (p.his_tp) addLine(p.his_tp, "#26a69a", LightweightCharts.LineStyle.Dashed, "原止盈");

    if (state.overlayBt && p.bt && p.bt.triggered) {
      addLine(p.bt.sl, "#f0d48a", LightweightCharts.LineStyle.Dashed, "机械止损");
      addLine(p.bt.tp, "#7eb6ff", LightweightCharts.LineStyle.Dashed, "机械止盈");
    }

    if (state.overlayVideo) {
      plans.forEach(function (o) {
        if (o.video_id === p.video_id && o.plan_id !== p.plan_id && o.trig) {
          addLine(o.trig, triggerColor(o), LightweightCharts.LineStyle.Dotted, o.plan_id);
        }
      });
    }

    var markers = [];
    var pubIdx = candleIndexAt(rows, p.pub_ts);
    markers.push({
      time: rows[pubIdx][0],
      position: "aboveBar",
      color: "#d4a017",
      shape: "circle",
      text: "发布"
    });
    var endTs = p.pub_ts + 7 * 86400;
    if (state.overlayBt && p.bt && p.bt.triggered) {
      var eIdx = candleIndexAt(rows, p.bt.entry_ts);
      var xIdx = candleIndexAt(rows, p.bt.exit_ts);
      markers.push({
        time: rows[eIdx][0],
        position: isShortDir(p.dir) || p.family === "F4" ? "aboveBar" : "belowBar",
        color: "#3d8bfd",
        shape: isShortDir(p.dir) || p.family === "F4" ? "arrowDown" : "arrowUp",
        text: "入场"
      });
      markers.push({
        time: rows[xIdx][0],
        position: "aboveBar",
        color: p.bt.net_r > 0 ? "#26a69a" : "#ef5350",
        shape: "square",
        text: "离场 " + fmtR(p.bt.net_r)
      });
      endTs = p.bt.exit_ts;
    }
    markers.sort(function (a, b) { return a.time - b.time; });
    var uniq = [];
    markers.forEach(function (m) {
      if (uniq.length && uniq[uniq.length - 1].time === m.time) {
        uniq[uniq.length - 1].text += " / " + m.text;
      } else {
        uniq.push(m);
      }
    });
    series.setMarkers(uniq);

    var fromIdx = Math.max(0, pubIdx - 25);
    var toIdx = Math.min(rows.length - 1, candleIndexAt(rows, endTs) + 25);
    if (toIdx <= fromIdx) toIdx = Math.min(rows.length - 1, fromIdx + 10);
    if (rows[toIdx][0] <= rows[fromIdx][0]) {
      chart.timeScale().fitContent();
    } else {
      chart.timeScale().setVisibleRange({
        from: rows[fromIdx][0],
        to: rows[toIdx][0]
      });
    }
  }

  function setTF(tf) {
    state.tf = tf;
    Array.prototype.forEach.call($("tfSeg").querySelectorAll("button"), function (b) {
      b.classList.toggle("on", b.getAttribute("data-tf") === tf);
    });
    series.setData(toChartData(candles[tf]));
    var p = findPlan(state.selectedId);
    if (p) drawPlan(p);
    else chart.timeScale().fitContent();
  }

  function initChart() {
    var el = $("chart");
    chart = LightweightCharts.createChart(el, {
      layout: { background: { color: "#0b0f14" }, textColor: "#c9d1d9" },
      grid: { vertLines: { color: "#1c2430" }, horzLines: { color: "#1c2430" } },
      rightPriceScale: { borderColor: "#223044" },
      timeScale: { borderColor: "#223044", timeVisible: true, secondsVisible: false },
      crosshair: { mode: LightweightCharts.CrosshairMode.Normal }
    });
    series = chart.addCandlestickSeries({
      upColor: "#26a69a",
      downColor: "#ef5350",
      borderUpColor: "#26a69a",
      borderDownColor: "#ef5350",
      wickUpColor: "#26a69a",
      wickDownColor: "#ef5350"
    });
    series.setData(toChartData(candles[state.tf]));
    function resize() {
      chart.applyOptions({ width: el.clientWidth, height: el.clientHeight });
    }
    resize();
    window.addEventListener("resize", resize);
    if (window.ResizeObserver) new ResizeObserver(resize).observe(el);
  }

  function completeness() {
    return (catalog && catalog.completeness) || {};
  }

  function renderInventory() {
    if (!catalog) return;
    var c = completeness();
    var cov = c.coverage || {};
    var cl = c.cleaning || {};
    var mac = c.macro || {};
    var mkt = c.market || {};
    $("completenessCards").innerHTML = [
      cardStat("3 年覆盖", (cov.videos || "—") + "/" + (cov.videos_expected || "—") + "（" + (cov.coverage_pct != null ? cov.coverage_pct.toFixed(1) : "—") + "%）",
        (cov.range || "—") + "，视频编号 TB-001 ~ TB-762。"),
      cardStat("清洗修复汇总", (cl.plans_raw || "—") + " → " + (cl.plans_rep_clean || "—"),
        "原始计划 " + (cl.plans_raw != null ? cl.plans_raw : "—") + " 条，去重代表 " + (cl.plans_rep_clean != null ? cl.plans_rep_clean : "—") + " 条。去重冲突 " + (cl.dup_conflicts_before != null ? cl.dup_conflicts_before : "—") + " → " + (cl.dup_conflicts_after != null ? cl.dup_conflicts_after : "—") + "；硬冲突 " + (cl.hard_conflicts_before != null ? cl.hard_conflicts_before : "—") + " → " + (cl.hard_conflicts_after != null ? cl.hard_conflicts_after : "—") + "；纯止盈显式标出 " + (cl.is_tp_only != null ? cl.is_tp_only : "—") + " 条。"),
      cardStat("宏观偏向覆盖", (mac.covered || "—") + "/" + (mac.videos || "—") + "（" + (mac.coverage_pct != null ? mac.coverage_pct.toFixed(1) : "—") + "%）",
        "含精补 " + (mac.grok_patch || "—") + " 条，confidence=low 为 " + (mac.confidence_low != null ? mac.confidence_low : "—") + "。"),
      cardStat("行情对齐", (mkt.aligned_bars || "—") + " 根 15m（" + (mkt.aligned_pct != null ? mkt.aligned_pct.toFixed(1) : "—") + "%）",
        "Bybit 永续 " + (mkt.bybit_rows || "—") + " 根与 Binance 现货重叠窗口对齐；Binance 现货共 " + (mkt.binance_rows || "—") + " 根。")
    ].join("");

    var b = c.boundaries || {};
    $("boundaryList").innerHTML = [
      "<li>dataset/records.jsonl 前 " + (b.records_meta_only || 617) + " 条（TB-001 ~ TB-617）仅含元信息；完整视频级抽取为后 " + (b.records_full || 145) + " 条（TB-618 ~ TB-762）。</li>",
      "<li>原视频 " + (b.stop_missing_pct != null ? b.stop_missing_pct.toFixed(2) : "99.86") + "% 未报止损价（披露 " + (b.stop_disclosed || 5) + " / " + (cl.plans_raw || 3653) + "），" + (b.target_missing_pct != null ? b.target_missing_pct.toFixed(2) : "89.68") + "% 未报目标价（披露 " + (b.target_disclosed || 377) + " / " + (cl.plans_raw || 3653) + "）。缺失字段如实留空，不编造。</li>",
      "<li>公开仓排除 raw/ 原始截图与逐字稿；页面与公开 JSON 只提供结构化衍生字段、公开行情与原视频时间戳跳转。</li>"
    ].join("");

    var famRows = c.family_table || [];
    $("familyDictTable").querySelector("tbody").innerHTML = famRows.map(function (r) {
      return "<tr><td>" + escapeHtml(r.family) + "</td><td>" + escapeHtml(r.meaning) + "</td><td>" +
        escapeHtml(String(r.raw_count)) + "</td><td>" + escapeHtml(String(r.rep_count)) + "</td><td>" +
        escapeHtml(r.raw_pct) + "</td></tr>";
    }).join("");

    renderAssets();
  }

  function cardStat(title, value, detail) {
    return "<article class='stat-card'><div class='k'>" + escapeHtml(title) + "</div><div class='v'>" +
      escapeHtml(value) + "</div><div class='d'>" + escapeHtml(detail) + "</div></article>";
  }

  function matchQ(blob, q) {
    if (!q) return true;
    return String(blob || "").toLowerCase().indexOf(q) !== -1;
  }

  function renderAssets() {
    var q = state.assetQ.trim().toLowerCase();
    var canon = ((catalog.completeness || {}).canonical_files) || [];
    $("canonicalCards").innerHTML = canon.filter(function (it) {
      return matchQ([it.path, it.purpose, it.rows_or_count, it.layer].join(" "), q);
    }).map(function (it) {
      return (
        "<article class='card'>" +
          "<div class='id'>权威入口 · " + escapeHtml(it.layer || "canonical") + "</div>" +
          "<h3>" + escapeHtml(it.path) + "</h3>" +
          "<div class='path'>" + escapeHtml(it.path) + "</div>" +
          "<p>" + escapeHtml(it.purpose || "") + "</p>" +
          "<div class='metrics'><span>rows/count: " + escapeHtml(String(it.rows_or_count)) + "</span><span>bytes: " + escapeHtml(String(it.bytes)) + "</span></div>" +
        "</article>"
      );
    }).join("") || "<div class='detail empty'>无匹配权威文件</div>";

    var rows = catalog.tier4 || [];
    $("tier4Cards").innerHTML = rows.filter(function (it) {
      return matchQ([it.id, it.path, it.scale, it.purpose, it.quality_notes, it.name].join(" "), q);
    }).map(function (it) {
      return (
        "<article class='card'>" +
          "<div class='id'>" + escapeHtml(it.id) + "</div>" +
          "<h3>" + escapeHtml(it.path || it.name || it.id) + "</h3>" +
          "<div class='path'>" + escapeHtml(it.path || "") + "</div>" +
          "<p>" + escapeHtml(it.purpose || it.conclusion || "") + "</p>" +
          "<div class='metrics'><span>" + escapeHtml(it.scale || "") + "</span></div>" +
          "<div class='limit'>" + escapeHtml(it.quality_notes || it.limitations || "") + "</div>" +
        "</article>"
      );
    }).join("") || "<div class='detail empty'>无匹配资产</div>";
  }

  function renderAppendix() {
    if (!catalog) return;
    var tb = $("verdictTable").querySelector("tbody");
    tb.innerHTML = (catalog.family_final_verdicts || []).map(function (r) {
      return "<tr><td>" + escapeHtml(r.family) + "</td><td>" + escapeHtml(r.verdict) + "</td><td>" +
        escapeHtml(r.summary) + "</td><td>" + escapeHtml(r.key_metrics) + "</td></tr>";
    }).join("");

    var q = state.catalogQ.trim().toLowerCase();
    var rows = catalog[state.tier] || [];
    var cards = rows.filter(function (it) {
      if (!q) return true;
      var blob = [it.id, it.name, it.module, it.conclusion, it.limitations, JSON.stringify(it.metrics || {})].join(" ").toLowerCase();
      return blob.indexOf(q) !== -1;
    }).map(function (it) {
      var mets = it.metrics || {};
      var chips = Object.keys(mets).slice(0, 10).map(function (k) {
        return "<span>" + escapeHtml(k) + ": " + escapeHtml(String(mets[k])) + "</span>";
      }).join("");
      return (
        "<article class='card'>" +
          "<div class='id'>" + escapeHtml(it.id) + " · " + escapeHtml(it.module || "") + "</div>" +
          "<h3>" + escapeHtml(it.name) + "</h3>" +
          "<p>" + escapeHtml(it.conclusion) + "</p>" +
          "<div class='metrics'>" + chips + "</div>" +
          "<div class='limit'>局限/风险：" + escapeHtml(it.limitations || "—") + "</div>" +
        "</article>"
      );
    }).join("");
    $("tierCards").innerHTML = cards || "<div class='detail empty'>无匹配条目</div>";
  }

  function showTab(tab) {
    Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (b) {
      var on = b.getAttribute("data-tab") === tab;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    $("tab-plans").classList.toggle("active", tab === "plans");
    $("tab-inventory").classList.toggle("active", tab === "inventory");
    $("tab-appendix").classList.toggle("active", tab === "appendix");
    if (tab === "plans" && chart) {
      chart.applyOptions({ width: $("chart").clientWidth, height: $("chart").clientHeight });
    }
  }

  function bindUI() {
    Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (btn) {
      btn.addEventListener("click", function () {
        showTab(btn.getAttribute("data-tab"));
      });
    });

    $("tfSeg").addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (b) setTF(b.getAttribute("data-tf"));
    });
    $("yearSeg").addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      state.year = b.getAttribute("data-year");
      Array.prototype.forEach.call($("yearSeg").querySelectorAll("button"), function (x) {
        x.classList.toggle("on", x === b);
      });
      state.page = 0;
      state.shown = PAGE_SIZE;
      applyFilters();
    });
    $("familySel").addEventListener("change", function () {
      state.family = $("familySel").value;
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("resultSel").addEventListener("change", function () {
      state.result = $("resultSel").value;
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("chkRep").addEventListener("change", function () {
      state.repOnly = $("chkRep").checked;
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("chkAB").addEventListener("change", function () {
      state.abOnly = $("chkAB").checked;
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("chkF8").addEventListener("change", function () {
      state.f8Only = $("chkF8").checked;
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("chkBtOverlay").addEventListener("change", function () {
      state.overlayBt = $("chkBtOverlay").checked;
      $("resultFilterWrap").hidden = !state.overlayBt;
      if (!state.overlayBt) {
        state.result = "all";
        $("resultSel").value = "all";
      }
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("planSearch").addEventListener("input", function () {
      state.q = $("planSearch").value;
      state.page = 0; state.shown = PAGE_SIZE; applyFilters();
    });
    $("planList").addEventListener("click", function (e) {
      var item = e.target.closest(".plan-item");
      if (item) selectPlan(item.getAttribute("data-id"), false);
    });
    $("btnPrev").addEventListener("click", function () {
      if (state.page > 0) { state.page -= 1; state.shown = PAGE_SIZE; renderList(); }
    });
    $("btnNext").addEventListener("click", function () {
      var maxPage = Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1);
      if (state.page < maxPage) { state.page += 1; state.shown = PAGE_SIZE; renderList(); }
    });
    $("btnMore").addEventListener("click", function () {
      state.shown += PAGE_SIZE;
      renderList();
    });
    $("tierSeg").addEventListener("click", function (e) {
      var b = e.target.closest("button");
      if (!b) return;
      state.tier = b.getAttribute("data-tier");
      Array.prototype.forEach.call($("tierSeg").querySelectorAll("button"), function (x) {
        x.classList.toggle("on", x === b);
      });
      renderAppendix();
    });
    $("catalogSearch").addEventListener("input", function () {
      state.catalogQ = $("catalogSearch").value;
      renderAppendix();
    });
    $("assetSearch").addEventListener("input", function () {
      state.assetQ = $("assetSearch").value;
      renderAssets();
    });
  }

  function boot() {
    bindUI();
    Promise.all([
      loadJSON("data/candles_1d.json"),
      loadJSON("data/candles_4h.json"),
      loadJSON("data/candles_1h.json"),
      loadJSON("data/plans_all.json"),
      loadJSON("data/catalog_summary.json")
    ]).then(function (arr) {
      candles["1d"] = arr[0];
      candles["4h"] = arr[1];
      candles["1h"] = arr[2];
      plans = arr[3];
      catalog = arr[4];
      initChart();
      applyFilters();
      renderInventory();
      renderAppendix();
      $("loadMask").classList.add("hide");
    }).catch(function (err) {
      $("loadMask").textContent = "加载失败：" + err.message;
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
