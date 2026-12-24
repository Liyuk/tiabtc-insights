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

  var PAGE_SIZE = 80;
  var state = {
    tf: "1h",
    year: "all",
    family: "all",
    repOnly: false,
    abOnly: false,
    f8Only: false,
    result: "all",
    q: "",
    page: 0,
    shown: PAGE_SIZE,
    selectedId: null,
    overlayVideo: false,
    tier: "tier1",
    catalogQ: ""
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

  function fmtPx(x) {
    if (x === null || x === undefined || x === "") return "—";
    return Number(x).toLocaleString("en-US", { maximumFractionDigits: 1 });
  }
  function fmtR(x) {
    if (x === null || x === undefined) return "—";
    var n = Number(x);
    return (n > 0 ? "+" : "") + n.toFixed(3) + "R";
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
      grok_patch: "宏观补丁",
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
      if (state.result !== "all" && resultOf(p) !== state.result) return false;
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
      else if (still) renderDetail(findPlan(state.selectedId));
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
    var trig = 0, wins = 0, sumR = 0, nR = 0;
    filtered.forEach(function (p) {
      if (btTriggered(p)) {
        trig += 1;
        nR += 1;
        sumR += Number(p.bt.net_r) || 0;
        if (p.bt.net_r > 0) wins += 1;
      }
    });
    $("kpiN").textContent = String(n);
    $("kpiTrig").textContent = String(trig);
    $("kpiWR").textContent = nR ? ((wins / nR) * 100).toFixed(1) + "%" : "—";
    $("kpiR").textContent = nR ? fmtR(sumR / nR) : "—";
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
      var st = resultOf(p);
      var badge = st === "win" ? "盈利" : st === "loss" ? "亏损" : st === "untrig" ? "未触发" : "非回测";
      var cls = st === "win" ? "win" : st === "loss" ? "loss" : "flat";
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
      btHtml = "<div class='bt-box'>1H 因果回测：未触发<br>原因：" + escapeHtml(reasonZh(p.bt.reason)) + "</div>";
    } else {
      btHtml =
        "<div class='bt-box'>" +
          "<div>1H 因果回测：已触发</div>" +
          "<div>入场 " + fmtPx(p.bt.entry) + " · 止损 " + fmtPx(p.bt.sl) + " · 止盈 " + fmtPx(p.bt.tp) + "</div>" +
          "<div>离场 " + fmtPx(p.bt.exit) + " · " + escapeHtml(reasonZh(p.bt.reason)) + " · 净 R " + fmtR(p.bt.net_r) + "</div>" +
        "</div>";
    }
    box.innerHTML =
      "<h3>" + escapeHtml(p.chrono_id + " · " + p.plan_id) + "</h3>" +
      "<div>" + escapeHtml(p.title) + "</div>" +
      "<div class='kv'>" +
        "<span>日期</span><div>" + escapeHtml(p.date) + "</div>" +
        "<span>家族</span><div>" + escapeHtml(familyLabel(p.family, p.family_zh)) + "</div>" +
        "<span>类型</span><div>" + escapeHtml(p.playbook_type || "—") + "</div>" +
        "<span>方向</span><div>" + escapeHtml(p.dir) + " · 等级 " + escapeHtml(p.grade) + "</div>" +
        "<span>结构位</span><div>" + escapeHtml(p.structure || "—") + "</div>" +
        "<span>触发价</span><div>" + fmtPx(p.trig) + "</div>" +
        "<span>原止损/止盈</span><div>" + fmtPx(p.his_sl) + " / " + fmtPx(p.his_tp) + "</div>" +
        "<span>F8（宏观偏向与不做过滤）</span><div>" + escapeHtml(biasZh(p.macro_bias)) + " · 来源 " + escapeHtml(sourceZh(p.bias_source)) + "</div>" +
        "<span>代表/仅止盈</span><div>" + (p.rep ? "去重代表" : "重复计划") + " · " + (p.is_tp_only ? "仅止盈" : "非仅止盈") + "</div>" +
      "</div>" +
      btHtml +
      "<div><a class='yt-btn' target='_blank' rel='noopener noreferrer' href='" + ytJump(p) + "'>↗ 打开原视频 " + fmtMMSS(p.ts_sec) + "</a></div>" +
      "<label class='overlay-row chk'><input type='checkbox' id='chkOverlay'" + (state.overlayVideo ? " checked" : "") + " /> 叠加同视频全部计划</label>";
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

    if (p.trig) addLine(p.trig, triggerColor(p), LightweightCharts.LineStyle.Solid, "触发");
    if (p.bt && p.bt.triggered) {
      addLine(p.bt.sl, "#ef5350", LightweightCharts.LineStyle.Dashed, "止损");
      addLine(p.bt.tp, "#26a69a", LightweightCharts.LineStyle.Dashed, "止盈");
    } else {
      if (p.his_sl) addLine(p.his_sl, "#ef5350", LightweightCharts.LineStyle.Dashed, "原止损");
      if (p.his_tp) addLine(p.his_tp, "#26a69a", LightweightCharts.LineStyle.Dashed, "原止盈");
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
    if (p.bt && p.bt.triggered) {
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
        text: "离场"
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

  function renderCatalog() {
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

  function bindUI() {
    Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (btn) {
      btn.addEventListener("click", function () {
        var tab = btn.getAttribute("data-tab");
        Array.prototype.forEach.call(document.querySelectorAll(".tab"), function (b) {
          b.classList.toggle("active", b === btn);
          b.setAttribute("aria-selected", b === btn ? "true" : "false");
        });
        $("tab-plans").classList.toggle("active", tab === "plans");
        $("tab-catalog").classList.toggle("active", tab === "catalog");
        if (tab === "plans" && chart) {
          chart.applyOptions({ width: $("chart").clientWidth, height: $("chart").clientHeight });
        }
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
      renderCatalog();
    });
    $("catalogSearch").addEventListener("input", function () {
      state.catalogQ = $("catalogSearch").value;
      renderCatalog();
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
      renderCatalog();
      $("loadMask").classList.add("hide");
    }).catch(function (err) {
      $("loadMask").textContent = "加载失败：" + err.message;
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
