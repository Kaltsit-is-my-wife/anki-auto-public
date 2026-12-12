/* Anki Auto Studio · Frontend Controller */

(() => {
  "use strict";

  const PRESETS = {
    deepseek: { base_url: "https://api.deepseek.com", model: "deepseek-flash", max_tokens: 12000 },
    openai: { base_url: "https://api.openai.com/v1", model: "gpt-4o-mini", max_tokens: 4000 },
    siliconflow: { base_url: "https://api.siliconflow.cn/v1", model: "deepseek-ai/DeepSeek-V3", max_tokens: 8000 },
    ollama: { base_url: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b", max_tokens: 4000 },
  };

  const TAB_META = {
    weekly: ["制卡工作台", "导入欧路双 CSV 词表，自动生成带高亮的真题记忆卡"],
    review: ["人工复核中心", "预览卡片正反面效果，一键批准、修改例句词义或延后"],
    notebook: ["生词本 & 纯单词", "日常攒词或导入单列单词 CSV，基于本地词库批量制卡"],
    corpus: ["查词 & 本地词库", "离线编译四六级/柯林斯/朗文词典并查询词形例句"],
    exports: ["导出历史 & 总表", "查看批次状态、预演并确认合并总表、管理延后队列"],
    settings: ["系统设置 & 环境诊断", "配置大模型 API 密钥、数据目录与个性化界面偏好"],
  };

  const STATUS_LABELS = {
    review_pending: ["待人工复核", "warn"],
    reviewed: ["审核完成 · 待生成", "ok"],
    exported: ["已导出 · 待导入合并", "ok"],
    merged: ["已合并总表", "ok"],
    drafted: ["已生成草稿", "soft"],
    initialized: ["已初始化", "soft"],
    empty: ["空批次 (0 卡)", "soft"],
    no_output: ["未导出", "warn"],
  };

  const state = {
    tab: "weekly",
    bootstrap: null,
    activeBatch: "",
    reviewData: null,
    reviewFilter: "pending",
    reviewSearch: "",
    selectedWord: "",
    selectedExampleId: null,
    previewMode: "split",
    lastArtifacts: null,
    exportsSubtab: "batches",
    nbStatus: "",
    lastLookupWord: "",
    userAdjustedMaxChars: false,
    pollTimer: null,
    previewTimer: null,
    prefs: {
      theme: localStorage.getItem("aa_theme") || "light",
      density: localStorage.getItem("aa_density") || "comfortable",
      scale: localStorage.getItem("aa_scale") || "normal",
      shortcuts: localStorage.getItem("aa_shortcuts") || "on",
    },
  };

  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  function safeCardHtml(raw) {
    return esc(raw)
      .replace(/&lt;span style='color:blue'&gt;/g, "<span style='color:var(--primary)'>")
      .replace(/&lt;\/span&gt;/g, "</span>")
      .replace(/&lt;b&gt;/g, "<b>")
      .replace(/&lt;\/b&gt;/g, "</b>")
      .replace(/&lt;br&gt;/g, "<br>")
      .replace(/&lt;mark class='word-hit'&gt;/g, "<mark class='word-hit'>")
      .replace(/&lt;\/mark&gt;/g, "</mark>");
  }

  function toast(msg, kind = "info") {
    const stack = $("toast-stack");
    if ([...stack.children].some((child) => child.textContent === msg)) {
      return;
    }
    const el = document.createElement("div");
    el.className = `toast ${kind}`;
    el.textContent = msg;
    stack.appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  async function api(path, options = {}) {
    const opts = { headers: { "Content-Type": "application/json" }, ...options };
    let res;
    try {
      res = await fetch(path, opts);
    } catch (_) {
      throw new Error("与本地工作台服务已断开：请确认启动黑框未关闭，或重新双击桌面快捷方式启动。");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `请求失败 (${res.status})`);
    }
    return data;
  }

  function applyPrefs() {
    document.documentElement.setAttribute("data-theme", state.prefs.theme);
    document.documentElement.setAttribute("data-density", state.prefs.density);
    document.documentElement.setAttribute("data-scale", state.prefs.scale);
    $("quick-theme-select").value = state.prefs.theme;
    $("pref-theme").value = state.prefs.theme;
    $("pref-density").value = state.prefs.density;
    $("pref-scale").value = state.prefs.scale;
    $("pref-shortcuts").value = state.prefs.shortcuts;
  }

  function savePref(key, value) {
    state.prefs[key] = value;
    localStorage.setItem(`aa_${key}`, value);
    applyPrefs();
  }

  /* Modal System */
  function openModal(title, bodyHtml, buttons = []) {
    $("modal-title").textContent = title;
    $("modal-body").innerHTML = bodyHtml;
    const foot = $("modal-foot");
    foot.innerHTML = "";
    buttons.forEach((b) => {
      const btn = document.createElement("button");
      btn.className = `btn ${b.cls || "btn-ghost"}`;
      btn.textContent = b.text;
      btn.onclick = () => b.onClick && b.onClick(closeModal);
      foot.appendChild(btn);
    });
    $("modal-backdrop").classList.remove("hidden");
  }

  function closeModal() {
    $("modal-backdrop").classList.add("hidden");
  }

  /* Tab Navigation */
  function switchTab(tab) {
    state.tab = tab;
    document.querySelectorAll(".nav-item").forEach((b) => {
      const isActive = b.dataset.tab === tab;
      b.classList.toggle("active", isActive);
      if (isActive) {
        b.setAttribute("aria-current", "page");
      } else {
        b.removeAttribute("aria-current");
        if (document.activeElement === b) b.blur();
      }
    });
    document.querySelectorAll(".view").forEach((v) => {
      v.classList.toggle("active", v.id === `view-${tab}`);
    });
    const [title, sub] = TAB_META[tab] || ["Anki Auto", ""];
    $("topbar-title").textContent = title;
    $("topbar-subtitle").textContent = sub;

    if (tab === "review") {
      loadReviewBatch($("review-batch-select").value || state.activeBatch);
    } else if (tab === "notebook") {
      refreshNotebook();
    } else if (tab === "corpus") {
      refreshCorpus();
    } else if (tab === "exports") {
      refreshExportsTab();
    } else if (tab === "settings") {
      refreshDoctor();
    }
  }

  /* Bootstrap & Batch Selector */
  async function refreshBootstrap(keepSelection = true) {
    const data = await api("/api/bootstrap");
    state.bootstrap = data;

    // Sidebar home & API status
    $("sidebar-home-path").textContent = data.home;
    const keyOk = data.settings.llm_api_key_set;
    $("api-status-dot").classList.toggle("ok", keyOk);
    $("api-status-text").textContent = keyOk ? `${data.settings.llm_model} 已就绪` : "待配置 API 密钥";

    // Badges
    const totalPending = data.batches.reduce((acc, b) => acc + (b.pending_review || 0), 0);
    const badgeRev = $("badge-review");
    badgeRev.textContent = totalPending;
    badgeRev.classList.toggle("hidden", totalPending === 0);

    const nbPending = data.notebook_stats?.pending || 0;
    const badgeNb = $("badge-notebook");
    badgeNb.textContent = nbPending;
    badgeNb.classList.toggle("hidden", nbPending === 0);

    const unmerged = data.exports.filter((x) => x.status === "exported").length;
    const badgeExp = $("badge-exports");
    badgeExp.textContent = unmerged;
    badgeExp.classList.toggle("hidden", unmerged === 0);

    $("badge-doctor").classList.toggle("hidden", Boolean(data.doctor.ok && keyOk));

    // Batch dropdowns
    const batches = data.batches || [];
    const globalSel = $("global-batch-select");
    const prevVal = keepSelection ? (state.activeBatch || globalSel.value) : "";
    globalSel.innerHTML = `<option value="">-- 新建 / 未选批次 --</option>` +
      batches.map((b) => {
        const tag = b.pending_review > 0 ? ` (待审 ${b.pending_review})` : b.has_output ? ` (${b.cards}卡)` : "";
        return `<option value="${esc(b.batch)}">${esc(b.batch + tag)}</option>`;
      }).join("");

    const reviewSel = $("review-batch-select");
    const reviewBatches = batches.filter((b) => b.review_total > 0);
    reviewSel.innerHTML = reviewBatches.length
      ? reviewBatches.map((b) => `<option value="${esc(b.batch)}">${esc(b.batch)} (待审 ${b.pending_review}/${b.review_total})</option>`).join("")
      : `<option value="">暂无复核批次</option>`;

    let targetBatch = prevVal;
    if (!targetBatch && data.demo?.batch && batches.some((b) => b.batch === data.demo.batch)) {
      targetBatch = data.demo.batch;
    }
    if (targetBatch && batches.some((b) => b.batch === targetBatch)) {
      state.activeBatch = targetBatch;
      globalSel.value = targetBatch;
      if (!$("input-batch").value) $("input-batch").value = targetBatch;
      if (reviewBatches.some((b) => b.batch === targetBatch)) {
        reviewSel.value = targetBatch;
      }
    }

    if (data.demo?.batch && state.activeBatch === data.demo.batch) {
      if (data.demo.cet && !$("input-cet-path").value) $("input-cet-path").value = data.demo.cet;
      if (data.demo.collins && !$("input-collins-path").value) $("input-collins-path").value = data.demo.collins;
    }

    fillSettingsForm(data.settings, data.doctor);
    renderWeeklyBatchState();

    if (data.job?.running) {
      startJobPolling();
    }
  }

  function clearCurrentBatchSelection() {
    state.activeBatch = "";
    state.lastArtifacts = null;
    $("global-batch-select").value = "";
    $("input-batch").value = "";
    $("input-cet-path").value = "";
    $("input-collins-path").value = "";
    renderWeeklyBatchState();
    toast("已切换为新建批次，你可以随时选择新 CSV。", "ok");
  }

  function updateStepper(activeIdx, warnIdx = -1, doneThrough = -1) {
    document.querySelectorAll("#weekly-stepper .step").forEach((el, idx) => {
      el.classList.remove("active", "done", "warn");
      if (idx === warnIdx) el.classList.add("warn");
      else if (idx <= doneThrough) el.classList.add("done");
      else if (idx === activeIdx) el.classList.add("active");
    });
  }

  async function renderWeeklyBatchState() {
    const data = state.bootstrap;
    if (!data) return;
    const batch = state.activeBatch || $("input-batch").value.trim();
    const info = data.batches.find((b) => b.batch === batch);
    const job = data.job || {};

    const banner = $("weekly-review-banner");
    const box = $("weekly-status-box");
    const pill = $("weekly-status-pill");
    const actions = $("weekly-artifact-actions");
    const previewCard = $("weekly-cards-preview-card");
    box.className = "status-box";

    if (job.running) {
      $("progress-track")?.classList.remove("hidden");
      $("weekly-progress-track").classList.remove("hidden");
      pill.className = "pill";
      pill.textContent = job.stage_label || "处理中";
      $("weekly-status-title").textContent = `正在执行：${job.stage_label || job.kind}`;
      $("weekly-status-sub").textContent = `批次 ${job.batch || batch} 正在运行中…`;
      $("weekly-log").textContent = (job.logs || []).join("\n");
      banner.classList.add("hidden");
      updateStepper(job.stage === "inspect" ? 0 : ["build", "verify", "merge"].includes(job.stage) ? 3 : 1, -1, 0);
      return;
    }

    $("weekly-progress-track").classList.add("hidden");
    if (job.logs?.length) {
      $("weekly-log").textContent = job.logs.join("\n");
    }

    if (!info) {
      pill.className = "pill soft";
      pill.textContent = "待命";
      $("weekly-status-title").textContent = "准备就绪";
      $("weekly-status-sub").textContent = "在左侧选择四六级和科林斯 CSV，点击「开始生成草稿」即可运行。";
      banner.classList.add("hidden");
      actions.classList.add("hidden");
      previewCard.classList.add("hidden");
      $("weekly-metrics").classList.add("hidden");
      updateStepper(0, -1, -1);
      return;
    }

    if (info.pending_review > 0) {
      banner.classList.remove("hidden");
      $("weekly-review-banner-title").textContent = `批次 ${info.batch} 有 ${info.pending_review} 个词条等待人工复核`;
      box.classList.add("warn");
      pill.className = "pill warn";
      pill.textContent = `待审核 ${info.pending_review} 项`;
      $("weekly-status-title").textContent = `草稿已生成，等待审核 ${info.pending_review} 项`;
      $("weekly-status-sub").textContent = "点击「立即进入人工复核」确认词义和例句；审完后点「恢复/继续批次」导出卡片。";
      actions.classList.add("hidden");
      previewCard.classList.add("hidden");
      updateStepper(2, 2, 1);
      return;
    }

    banner.classList.add("hidden");
    if (info.status === "reviewed") {
      box.classList.add("ok");
      pill.className = "pill ok";
      pill.textContent = "审核完成";
      $("weekly-status-title").textContent = `批次 ${info.batch} 已全部审核完成`;
      $("weekly-status-sub").textContent = "请点击左侧「恢复/继续批次」生成最终 Anki 卡片并完成硬校验。";
      actions.classList.add("hidden");
      previewCard.classList.add("hidden");
      updateStepper(3, -1, 2);
      return;
    }

    if (info.has_output || info.status === "exported" || info.status === "merged") {
      box.classList.add("ok");
      pill.className = "pill ok";
      pill.textContent = info.merged ? "已合并总表" : "校验通过";
      $("weekly-status-title").textContent = `批次 ${info.batch} 已完成 · ${info.cards} 张卡片`;
      $("weekly-status-sub").textContent = info.merged
        ? "卡片已导出并合并入历史总表。"
        : "已通过全部硬校验！可打开导出目录导入 Anki，之后点击下方按钮合并总表。";
      updateStepper(3, -1, 3);
      actions.classList.remove("hidden");
      $("btn-merge-now").classList.toggle("hidden", info.merged || info.cards === 0);

      const art = await api(`/api/batches/${encodeURIComponent(info.batch)}/artifacts`);
      state.lastArtifacts = art;
      const sum = art.summary || {};
      if (Object.keys(sum).length) {
        $("weekly-metrics").classList.remove("hidden");
        $("m-cards").textContent = sum.cards ?? info.cards;
        $("m-pending").textContent = sum.review_pending ?? 0;
        $("m-calls").textContent = `${sum.api_calls ?? 0} / ${sum.cache_hits ?? 0}`;
        $("m-tokens").textContent = sum.tokens?.total_tokens ?? 0;
      }
      renderExportedCardsPreview(art.cards || []);
      return;
    }

    pill.className = "pill soft";
    pill.textContent = info.status;
    $("weekly-status-title").textContent = `批次 ${info.batch} · ${info.status}`;
    $("weekly-status-sub").textContent = "可以点击「恢复/继续批次」继续执行后续阶段。";
  }

  function renderExportedCardsPreview(cards) {
    const cardWrap = $("weekly-cards-preview-card");
    const grid = $("weekly-cards-preview-grid");
    if (!cards.length) {
      cardWrap.classList.add("hidden");
      return;
    }
    cardWrap.classList.remove("hidden");
    const q = $("preview-cards-search").value.trim().toLowerCase();
    const filtered = q
      ? cards.filter((c) => c.word.toLowerCase().includes(q) || c.front_html.toLowerCase().includes(q) || c.back_html.toLowerCase().includes(q))
      : cards;
    $("weekly-cards-preview-meta").textContent = `共 ${cards.length} 张卡片（当前显示 ${filtered.length} 张）`;
    grid.innerHTML = filtered
      .map(
        (c) => `
      <div class="mini-anki-card">
        <div class="mini-anki-front">${safeCardHtml(c.front_html)}</div>
        <div class="mini-anki-back">${safeCardHtml(c.back_html)}</div>
      </div>`
      )
      .join("");
  }

  /* Job Polling */
  function startJobPolling() {
    if (state.pollTimer) clearInterval(state.pollTimer);
    state.pollTimer = setInterval(async () => {
      try {
        const job = await api("/api/jobs/current");
        if (state.bootstrap) state.bootstrap.job = job;
        renderWeeklyBatchState();
        if (!job.running) {
          clearInterval(state.pollTimer);
          state.pollTimer = null;
          if (job.batch) {
            state.activeBatch = job.batch;
            $("input-batch").value = job.batch;
          }
          await refreshBootstrap(true);
          if (job.status === "failed") {
            toast(job.error || job.result?.message || "任务执行失败", "error");
          } else if (job.status === "review_pending") {
            toast(`批次 ${job.batch} 进入人工复核，请确认待审词条。`, "ok");
          } else {
            toast(`${job.kind}已完成！`, "ok");
          }
          if (state.tab === "notebook") refreshNotebook();
          if (state.tab === "corpus") refreshCorpus();
        }
      } catch (err) {
        clearInterval(state.pollTimer);
        state.pollTimer = null;
      }
    }, 350);
  }

  /* Dropzones & File Picking */
  function setupDropzones() {
    document.querySelectorAll(".dropzone").forEach((zone) => {
      const role = zone.dataset.role;
      const inputId = role === "cet" ? "input-cet-path" : role === "collins" ? "input-collins-path" : "input-words-path";
      const fileInput = zone.querySelector(".dropzone-file");

      const handleFile = async (file) => {
        if (!file) return;
        const text = await file.text();
        const res = await api("/api/upload-csv", {
          method: "POST",
          body: JSON.stringify({ filename: file.name, content: text }),
        });
        $(inputId).value = res.path;
        if (res.inferred_batch) {
          if (role === "words" && !$("words-batch").value) $("words-batch").value = res.inferred_batch;
          if (role !== "words" && !$("input-batch").value) $("input-batch").value = res.inferred_batch;
        }
        toast(`已上传 ${res.filename}`, "ok");
      };

      zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("dragover"); });
      zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
      zone.addEventListener("drop", (e) => {
        e.preventDefault();
        zone.classList.remove("dragover");
        handleFile(e.dataTransfer.files[0]).catch((err) => toast(err.message, "error"));
      });
      fileInput.addEventListener("change", () => {
        handleFile(fileInput.files[0]).catch((err) => toast(err.message, "error"));
        fileInput.value = "";
      });
    });

    document.querySelectorAll("[data-upload]").forEach((btn) => {
      btn.onclick = () => {
        const role = btn.dataset.upload;
        $(`file-${role}`).click();
      };
    });

    document.querySelectorAll("[data-pick]").forEach((btn) => {
      btn.onclick = async () => {
        const role = btn.dataset.pick;
        const inputId = role === "cet" ? "input-cet-path" : role === "collins" ? "input-collins-path" : "input-words-path";
        try {
          const res = await api("/api/pick-file", { method: "POST", body: JSON.stringify({ kind: "csv" }) });
          if (res.path) {
            $(inputId).value = res.path;
            const m = res.path.match(/(\d{4}-\d{2}-\d{2})/);
            if (m && role !== "words" && !$("input-batch").value) $("input-batch").value = m[1];
          }
        } catch (err) {
          toast(err.message, "error");
        }
      };
    });
  }

  /* REVIEW STUDIO */
  async function loadReviewBatch(batch) {
    if (!batch) {
      state.reviewData = null;
      renderReviewWorkspace();
      return;
    }
    try {
      const data = await api(`/api/review/${encodeURIComponent(batch)}`);
      state.reviewData = data;
      $("review-batch-select").value = batch;
      const list = filteredReviewItems();
      if (!list.some((i) => i.word === state.selectedWord)) {
        state.selectedWord = list[0]?.word || "";
      }
      renderReviewWorkspace();
    } catch (err) {
      state.reviewData = null;
      renderReviewWorkspace();
    }
  }

  function filteredReviewItems() {
    if (!state.reviewData) return [];
    const q = state.reviewSearch.trim().toLowerCase();
    return state.reviewData.items.filter((item) => {
      if (state.reviewFilter === "pending" && item.status !== "pending") return false;
      if (state.reviewFilter === "done" && item.status !== "done") return false;
      if (q && !item.word.toLowerCase().includes(q)) return false;
      return true;
    });
  }

  function renderReviewWorkspace() {
    const data = state.reviewData;
    if (!data) {
      $("review-empty").classList.remove("hidden");
      $("review-active-pane").classList.add("hidden");
      $("review-word-list").innerHTML = "";
      $("review-progress-text").textContent = "0 / 0";
      $("review-progress-fill").style.width = "0%";
      $("btn-review-finish-build").classList.add("hidden");
      return;
    }

    const { total, pending, done } = data.counts;
    $("review-progress-text").textContent = `已处理 ${done} / ${total}`;
    $("review-progress-fill").style.width = total ? `${Math.round((done / total) * 100)}%` : "0%";
    $("btn-review-finish-build").classList.toggle("hidden", pending > 0);

    const items = filteredReviewItems();
    const listEl = $("review-word-list");
    listEl.innerHTML = items.length
      ? items
          .map((item) => {
            const active = item.word === state.selectedWord ? "active" : "";
            const badge = item.status === "done" ? `<span class="pill ok">${esc(item.decision?.action || "已审")}</span>` : `<span class="pill warn">待审</span>`;
            const reason = item.reasons[0]?.label || "请确认";
            return `
              <button class="word-list-item ${active}" data-word="${esc(item.word)}">
                <div>
                  <div>${esc(item.word)}</div>
                  <div class="word-list-sub">${esc(reason)}</div>
                </div>
                ${badge}
              </button>`;
          })
          .join("")
      : `<div class="muted" style="padding:12px">当前筛选下没有词条。</div>`;

    listEl.querySelectorAll(".word-list-item").forEach((btn) => {
      btn.onclick = () => selectReviewWord(btn.dataset.word);
    });

    const current = items.find((i) => i.word === state.selectedWord) || items[0];
    if (!current) {
      $("review-empty").classList.remove("hidden");
      $("review-active-pane").classList.add("hidden");
      return;
    }
    state.selectedWord = current.word;
    $("review-empty").classList.add("hidden");
    $("review-active-pane").classList.remove("hidden");

    const primary = current.draft.primary || {};
    const dec = current.decision || {};
    state.selectedExampleId =
      dec.primary_example_id || primary.example_id || current.candidates[0]?.example_id || null;

    $("rev-word-title").textContent = current.word;
    const statusPill = $("rev-item-status");
    statusPill.textContent = current.status === "done" ? `已裁决 (${dec.action})` : "待审核";
    statusPill.className = `pill ${current.status === "done" ? "ok" : "warn"}`;
    $("rev-confidence-pill").textContent = `把握：${primary.confidence || "unknown"}`;
    $("rev-uncommon-pill").classList.toggle("hidden", !primary.uncommon_sense);

    $("rev-reasons").innerHTML = current.reasons
      .map((r) => `<span class="pill warn">${esc(r.label)}</span>`)
      .join("");
    $("rev-llm-reason").textContent = primary.reason ? `模型说明：${primary.reason}` : "";

    $("rev-meaning-input").value = dec.primary_meaning || primary.meaning || "";
    $("rev-comment-input").value = dec.comment || "";

    renderCandidates(current);

    $("rev-senses-list").innerHTML = current.senses.length
      ? current.senses.map((s) => `<div><strong>${esc(s.pos)}</strong> ${esc(s.zh)}</div>`).join("")
      : `<div class="muted">暂无柯林斯义项</div>`;

    const extraLines = [];
    const supp = current.draft.supplement || {};
    if (supp.action && supp.action !== "none") {
      extraLines.push(`<div><strong>补卡建议：</strong>${esc(supp.meaning || supp.action)} <span class="muted">(${esc(supp.reason || "")})</span></div>`);
    }
    if (current.previous?.length) {
      current.previous.forEach((p) => {
        extraLines.push(`<div><strong>历史 (${esc(p.batch)})：</strong>${esc(p.meaning)}</div>`);
      });
    }
    $("rev-extra-info").innerHTML = extraLines.length ? extraLines.join("") : `<div class="muted">无补卡或历史记录</div>`;

    const hasSupp = Boolean(supp.action && supp.action !== "none") || Boolean(supp.example_id);
    const suppEditor = $("rev-supp-editor");
    suppEditor.classList.toggle("hidden", !hasSupp && !dec.supplement_example_id);
    if (hasSupp || dec.supplement_example_id) {
      $("rev-drop-supp").checked = Boolean(dec.drop_supplement);
      $("rev-supp-meaning").value = dec.supplement_meaning || supp.meaning || "";
      $("rev-supp-example").innerHTML =
        `<option value="">沿用草稿补卡例句 (${esc(supp.example_id || "无")})</option>` +
        current.candidates.map((c) => `<option value="${esc(c.example_id)}">${esc(c.example_id)} · ${esc(c.en.slice(0, 60))}</option>`).join("");
      if (dec.supplement_example_id) $("rev-supp-example").value = dec.supplement_example_id;
    }

    updateLiveCardPreview(current);
  }

  function renderCandidates(item) {
    const list = $("rev-candidate-list");
    if (!item.candidates.length) {
      list.innerHTML = `<div class="muted">本词条没有可用的真题例句候选，建议使用「仅留词义兜底 (F)」或「延后处理 (D)」。</div>`;
      return;
    }
    const draftExId = item.draft.primary?.example_id;
    list.innerHTML = item.candidates
      .map((c) => {
        const selected = c.example_id === state.selectedExampleId ? "selected" : "";
        const isDraft = c.example_id === draftExId ? `<span class="pill soft">草稿推荐</span>` : "";
        const flags = (c.flags || []).map((f) => `<span class="pill warn">${esc(f)}</span>`).join("");
        return `
          <div class="candidate-item ${selected}" data-exid="${esc(c.example_id)}">
            <div class="cand-meta">
              <span>${esc(c.source)} (${esc(c.example_id)})</span>
              <span>${isDraft} ${flags}</span>
            </div>
            <div class="cand-en">${safeCardHtml(c.en_highlight_html || c.en)}</div>
            ${c.zh ? `<div class="cand-zh">${esc(c.zh)}</div>` : ""}
          </div>`;
      })
      .join("");

    list.querySelectorAll(".candidate-item").forEach((el) => {
      el.onclick = () => {
        state.selectedExampleId = el.dataset.exid;
        renderCandidates(item);
        updateLiveCardPreview(item);
      };
    });
  }

  function selectReviewWord(word) {
    state.selectedWord = word;
    renderReviewWorkspace();
  }

  function stepReviewWord(delta) {
    const items = filteredReviewItems();
    if (!items.length) return;
    const idx = items.findIndex((i) => i.word === state.selectedWord);
    const next = items[(Math.max(0, idx) + delta + items.length) % items.length];
    if (next) selectReviewWord(next.word);
  }

  async function updateLiveCardPreview(item) {
    if (!item) return;
    const cand = item.candidates.find((c) => c.example_id === state.selectedExampleId);
    const meaning = $("rev-meaning-input").value.trim() || item.draft.primary?.meaning || "";
    const mode = !cand && item.draft.recommendation === "fallback" ? "fallback" : "primary";
    try {
      const res = await api("/api/preview-card", {
        method: "POST",
        body: JSON.stringify({
          word: item.word,
          meaning,
          english: cand?.en || "",
          translation: cand?.zh || "",
          mode,
          uncommon_sense: Boolean(item.draft.primary?.uncommon_sense),
          max_chars: Number($("range-max-chars").value || 240),
        }),
      });
      $("rev-front-html").innerHTML = safeCardHtml(res.front_html);
      $("rev-back-html").innerHTML = safeCardHtml(res.back_html);
      $("rev-flip-front-html").innerHTML = safeCardHtml(res.front_html);
      $("rev-flip-back-html").innerHTML = safeCardHtml(res.back_html);
      const warnEl = $("rev-preview-warn");
      warnEl.textContent = res.warning || "";
      warnEl.classList.toggle("hidden", !res.warning);
    } catch (_) {
      // ignore transient preview errors
    }
  }

  async function submitReviewDecision(action, extra = {}) {
    const batch = state.reviewData?.batch;
    const items = filteredReviewItems();
    const current = items.find((i) => i.word === state.selectedWord);
    if (!batch || !current) return;

    const payload = {
      word: current.word,
      action,
      comment: $("rev-comment-input").value.trim(),
      ...extra,
    };
    try {
      const res = await api(`/api/review/${encodeURIComponent(batch)}/decide`, {
        method: "POST",
        body: JSON.stringify(payload),
      });
      state.reviewData = res.review;
      const nextList = filteredReviewItems();
      state.selectedWord = nextList[0]?.word || current.word;
      renderReviewWorkspace();
      await refreshBootstrap(true);
      toast(`${current.word}：已保存 (${action})${res.warnings?.length ? " · " + res.warnings[0] : ""}`, "ok");
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function triggerFallbackModal() {
    const items = filteredReviewItems();
    const current = items.find((i) => i.word === state.selectedWord);
    if (!current) return;
    const initial = $("rev-meaning-input").value.trim() || current.draft.primary?.meaning || "";
    openModal(
      `仅保留词义兜底 · ${current.word}`,
      `<div class="field-group">
        <label class="field-label" for="modal-fb-meaning">确认纯词义卡片释义（无例句）</label>
        <input type="text" id="modal-fb-meaning" class="input" value="${esc(initial)}" />
      </div>`,
      [
        { text: "取消", cls: "btn-ghost", onClick: (close) => close() },
        {
          text: "确认生成兜底卡",
          cls: "btn-primary",
          onClick: async (close) => {
            const meaning = $("modal-fb-meaning").value.trim();
            if (!meaning) { toast("兜底卡片必须填写词义。", "error"); return; }
            close();
            await submitReviewDecision("fallback", { primary_meaning: meaning });
          },
        },
      ]
    );
  }

  /* NOTEBOOK & WORDS */
  async function refreshNotebook() {
    const res = await api(`/api/notebook${state.nbStatus ? `?status=${encodeURIComponent(state.nbStatus)}` : ""}`);
    const st = res.stats || {};
    $("nb-stat-total").textContent = st.total ?? 0;
    $("nb-stat-pending").textContent = st.pending ?? 0;
    $("nb-stat-review").textContent = st.review_pending ?? 0;
    $("nb-stat-processed").textContent = st.processed ?? 0;
    $("nb-stat-deferred").textContent = st.deferred ?? 0;
    $("nb-stat-failed").textContent = st.failed ?? 0;

    const body = $("nb-table-body");
    body.innerHTML = res.words.length
      ? res.words
          .map(
            (w) => `
          <tr>
            <td class="col-nowrap"><strong>${esc(w.word)}</strong></td>
            <td class="col-nowrap"><span class="pill soft">${esc(w.status)}</span></td>
            <td class="col-nowrap">${esc(w.batch || "-")}</td>
            <td class="muted">${esc(w.note || "-")}</td>
            <td class="muted col-nowrap">${esc(w.updated_at || w.added_at || "-")}</td>
            <td class="col-nowrap"><button class="btn btn-danger-ghost btn-sm" data-rm="${esc(w.word)}">移除</button></td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="6" class="muted">生词本暂无记录</td></tr>`;

    body.querySelectorAll("[data-rm]").forEach((btn) => {
      btn.onclick = async () => {
        await api("/api/notebook/remove", { method: "POST", body: JSON.stringify({ words: [btn.dataset.rm] }) });
        toast(`已移除 ${btn.dataset.rm}`, "ok");
        refreshNotebook();
        refreshBootstrap(true);
      };
    });
  }

  /* CORPUS & LOOKUP */
  async function refreshCorpus() {
    const st = await api("/api/corpus/status");
    $("corpus-dicts-root").textContent = st.dictionaries_root;
    $("corpus-db-path").textContent = st.corpus_path;
    const pill = $("corpus-status-pill");
    pill.textContent = st.corpus_exists ? `已编译 (${st.built_dictionaries.length} 本词典)` : "未编译";
    pill.className = `pill ${st.corpus_exists ? "ok" : "warn"}`;

    const listEl = $("corpus-dicts-list");
    if (st.built_dictionaries.length) {
      listEl.innerHTML = st.built_dictionaries
        .map((d) => `<div><strong>${esc(d.display_name)}</strong> (${esc(d.dict_id)} · ${esc(d.format)}) — ${d.entry_count} 词条</div>`)
        .join("");
    } else if (st.discovered_sources.length) {
      listEl.innerHTML = st.discovered_sources
        .map((d) => `<div>已发现待编译：<strong>${esc(d.display_name)}</strong> (${esc(d.path)})</div>`)
        .join("");
    } else {
      listEl.innerHTML = `<div class="muted">${esc(st.discovery_error || "尚未发现词典文件，请将 cet / collins / longman 目录放入上述词典根目录。")}</div>`;
    }
  }

  async function doLookup() {
    const word = $("lookup-input").value.trim();
    if (!word) return;
    try {
      const res = await api(`/api/lookup?word=${encodeURIComponent(word)}`);
      state.lastLookupWord = res.matched_word || res.word;
      $("btn-lookup-add-nb").classList.remove("hidden");
      const area = $("lookup-result-area");
      if (!res.found) {
        area.innerHTML = `<div class="status-box warn"><div class="status-title">未在本地词库找到 ${esc(word)}</div><div class="status-sub">${esc((res.notes || []).join(" · "))}</div></div>`;
        return;
      }
      const cetHtml = (res.cet_examples || [])
        .map((e) => `<div class="candidate-item"><div class="cand-meta"><span>${esc(e.source)}</span></div><div class="cand-en">${esc(e.en)}</div><div class="cand-zh">${esc(e.zh)}</div></div>`)
        .join("");
      const colHtml = (res.collins_senses || [])
        .map((s) => `<div><strong>${esc(s.pos)}</strong> ${esc(s.zh)}</div>`)
        .join("");
      const fbHtml = (res.fallback_examples || [])
        .map((e) => `<div class="candidate-item"><div class="cand-meta"><span>${esc(e.source)} (兜底)</span></div><div class="cand-en">${esc(e.en)}</div><div class="cand-zh">${esc(e.zh)}</div></div>`)
        .join("");
      area.innerHTML = `
        <div class="word-title-row"><h3>${esc(res.word)}</h3>${res.matched_word && res.matched_word !== res.word ? `<span class="pill soft">匹配原形：${esc(res.matched_word)}</span>` : ""}</div>
        ${colHtml ? `<div><h4>柯林斯义项</h4>${colHtml}</div>` : ""}
        ${cetHtml ? `<div><h4>四六级 / 考研真题例句 (${res.cet_examples.length})</h4>${cetHtml}</div>` : ""}
        ${fbHtml ? `<div><h4>朗文备用例句 (${res.fallback_examples.length})</h4>${fbHtml}</div>` : ""}`;
    } catch (err) {
      $("lookup-result-area").innerHTML = `<div class="status-box danger"><div class="status-title">${esc(err.message)}</div></div>`;
    }
  }

  /* EXPORTS & MASTER & DEFERRED */
  async function refreshExportsTab() {
    if (state.exportsSubtab === "batches") {
      const res = await api("/api/exports");
      const body = $("exports-table-body");
      body.innerHTML = res.exports.length
        ? res.exports
            .map((r) => {
              const [label, cls] = STATUS_LABELS[r.status] || [r.status, "soft"];
              const canMerge = r.status === "exported" && r.cards > 0;
              return `
                <tr>
                  <td class="col-nowrap"><strong>${esc(r.batch)}</strong></td>
                  <td class="col-nowrap"><span class="pill ${cls}">${esc(label)}</span></td>
                  <td class="col-nowrap">${r.cards}</td>
                  <td class="muted col-nowrap">${esc(r.exported_at || "-")}</td>
                  <td class="muted col-nowrap">${esc(r.merged_at || "-")}</td>
                  <td class="col-nowrap">
                    <div class="btn-row">
                      <button class="btn btn-ghost btn-sm" data-exp-view="${esc(r.batch)}">预览卡片</button>
                      ${canMerge ? `<button class="btn btn-primary btn-sm" data-exp-merge="${esc(r.batch)}">合并总表</button>` : ""}
                    </div>
                  </td>
                </tr>`;
            })
            .join("")
        : `<tr><td colspan="6" class="muted">暂无已导出批次</td></tr>`;

      body.querySelectorAll("[data-exp-view]").forEach((b) => {
        b.onclick = () => {
          state.activeBatch = b.dataset.expView;
          $("global-batch-select").value = b.dataset.expView;
          switchTab("weekly");
          renderWeeklyBatchState();
        };
      });
      body.querySelectorAll("[data-exp-merge]").forEach((b) => {
        b.onclick = () => openMergeModal(b.dataset.expMerge);
      });
    } else if (state.exportsSubtab === "master") {
      const q = $("master-search-input").value.trim();
      const res = await api(`/api/master?q=${encodeURIComponent(q)}`);
      $("master-total-meta").textContent = `共 ${res.total} 条总表记录（最多显示最近 500 条）`;
      $("master-table-body").innerHTML = res.records.length
        ? res.records
            .map((r) => `<tr><td class="col-nowrap"><strong>${esc(r.word)}</strong></td><td class="col-nowrap">${esc(r.batch)}</td><td class="col-nowrap">${esc(r.type)}</td><td>${esc(r.meaning)}</td><td>${esc(r.front_en)}</td><td class="muted col-nowrap">${esc(r.source_file)}</td></tr>`)
            .join("")
        : `<tr><td colspan="6" class="muted">总表暂无匹配记录</td></tr>`;
    } else {
      const res = await api("/api/deferred");
      $("deferred-table-body").innerHTML = res.words.length
        ? res.words
            .map((w) => {
              const blockers = (w.blocked_by || []).map((b) => `${b.owner_word}(${b.owner_batch})`).join(", ");
              return `<tr><td class="col-nowrap"><strong>${esc(w.word)}</strong></td><td class="col-nowrap">${esc(w.deferred_from)}</td><td class="col-nowrap"><span class="pill ${w.status === "open" ? "warn" : "ok"}">${esc(w.status)}</span></td><td>${esc(w.reason)}${blockers ? " · 被占用：" + esc(blockers) : ""}</td><td class="col-nowrap">${esc(w.resolved_in || "-")}</td><td class="muted">${esc(w.note || "-")}</td></tr>`;
            })
            .join("")
        : `<tr><td colspan="6" class="muted">延后队列为空</td></tr>`;
    }
  }

  async function openMergeModal(batch) {
    try {
      const dry = await api(`/api/exports/${encodeURIComponent(batch)}/merge`, {
        method: "POST",
        body: JSON.stringify({ dry_run: true }),
      });
      openModal(
        `确认合并总表 · 批次 ${batch}`,
        `<p>请确认你已将导出文件导入 Anki 客户端。合并后，这些正面例句将被加入历史去重库。</p>
         <div class="kv-list">
           <div><strong>本批写入记录数：</strong>${dry.master_records_for_batch}</div>
           <div><strong>合并前总表行数：</strong>${dry.master_total_before}</div>
           <div><strong>合并后总表行数：</strong>${dry.master_total_after}</div>
         </div>`,
        [
          { text: "取消", cls: "btn-ghost", onClick: (close) => close() },
          {
            text: "确认合并写入总表",
            cls: "btn-primary",
            onClick: async (close) => {
              await api(`/api/exports/${encodeURIComponent(batch)}/merge`, {
                method: "POST",
                body: JSON.stringify({ dry_run: false }),
              });
              close();
              toast(`批次 ${batch} 已幂等合并至总表！`, "ok");
              await refreshBootstrap(true);
              if (state.tab === "exports") refreshExportsTab();
            },
          },
        ]
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  /* SETTINGS & DOCTOR */
  function fillSettingsForm(s, doc) {
    $("cfg-base-url").value = s.llm_base_url || "";
    $("cfg-model").value = s.llm_model || "";
    $("cfg-max-tokens").value = s.llm_max_tokens || 12000;
    $("cfg-timeout").value = s.llm_timeout_seconds || 30;
    $("cfg-retries").value = s.llm_max_retries ?? 2;
    $("cfg-max-chars").value = s.max_example_chars || 240;
    $("cfg-json-mode").checked = Boolean(s.llm_json_mode);
    $("cfg-home-path").value = s.home || "";
    if (!state.userAdjustedMaxChars) {
      $("range-max-chars").value = s.max_example_chars || 240;
      $("val-max-chars").textContent = s.max_example_chars || 240;
    }

    const badge = $("cfg-key-badge");
    badge.textContent = s.llm_api_key_set ? `已配置 (${s.llm_api_key_masked})` : "未配置";
    badge.className = `pill ${s.llm_api_key_set ? "ok" : "warn"}`;

    if (doc) renderDoctorList(doc);
  }

  function renderDoctorList(doc) {
    $("doctor-list").innerHTML = (doc.checks || [])
      .map(
        (c) => `
        <div class="doctor-item">
          <div>
            <strong>${esc(c.label)}</strong>
            <div class="muted">${esc(c.value)}</div>
          </div>
          <span class="pill ${c.ok ? "ok" : "warn"}">${c.ok ? "正常" : "待完善"}</span>
        </div>`
      )
      .join("");
  }

  async function refreshDoctor() {
    const doc = await api("/api/doctor");
    renderDoctorList(doc);
  }

  /* Bind Events */
  function bindEvents() {
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.onclick = () => switchTab(b.dataset.tab);
    });
    $("btn-home-pill").onclick = () => switchTab("settings");

    $("global-batch-select").onchange = async (e) => {
      state.activeBatch = e.target.value;
      if (!state.activeBatch) {
        clearCurrentBatchSelection();
        return;
      }
      $("input-batch").value = state.activeBatch;
      const demo = state.bootstrap?.demo;
      if (demo?.batch === state.activeBatch) {
        if (demo.cet) $("input-cet-path").value = demo.cet;
        if (demo.collins) $("input-collins-path").value = demo.collins;
      } else {
        try {
          const art = await api(`/api/batches/${encodeURIComponent(state.activeBatch)}/artifacts`);
          const inputs = art.summary?.inputs || {};
          if (inputs.cet) $("input-cet-path").value = inputs.cet;
          if (inputs.collins) $("input-collins-path").value = inputs.collins;
        } catch (_) {
          // ignore if batch has no saved artifacts yet
        }
      }
      renderWeeklyBatchState();
    };
    $("btn-new-batch").onclick = clearCurrentBatchSelection;
    $("btn-banner-new").onclick = clearCurrentBatchSelection;
    $("btn-reset-form").onclick = clearCurrentBatchSelection;

    $("quick-theme-select").onchange = (e) => savePref("theme", e.target.value);
    $("pref-theme").onchange = (e) => savePref("theme", e.target.value);
    $("pref-density").onchange = (e) => savePref("density", e.target.value);
    $("pref-scale").onchange = (e) => savePref("scale", e.target.value);
    $("pref-shortcuts").onchange = (e) => savePref("shortcuts", e.target.value);

    $("modal-close").onclick = closeModal;
    $("modal-backdrop").onclick = (e) => { if (e.target === $("modal-backdrop")) closeModal(); };
    $("btn-shortcuts").onclick = () => {
      openModal(
        "审核键盘快捷键",
        `<div class="kv-list">
          <div><code>A</code> — 批准当前词条草稿</div>
          <div><code>C</code> — 保存选中的例句和修改后的词义</div>
          <div><code>F</code> — 生成仅保留词义的兜底卡</div>
          <div><code>D</code> — 延后处理（放入延后队列）</div>
          <div><code>S</code> — 跳过本词（不出卡）</div>
          <div><code>N / P</code> — 下一条 / 上一条待审核词条</div>
          <div class="muted">提示：在输入框内打字时会自动屏蔽快捷键，不会误触。</div>
        </div>`,
        [{ text: "知道了", cls: "btn-primary", onClick: (c) => c() }]
      );
    };

    $("range-concurrency").oninput = (e) => { $("val-concurrency").textContent = e.target.value; };
    $("range-max-chars").oninput = (e) => {
      state.userAdjustedMaxChars = true;
      $("val-max-chars").textContent = e.target.value;
    };
    $("preview-cards-search").oninput = () => renderExportedCardsPreview(state.lastArtifacts?.cards || []);

    $("btn-start-weekly").onclick = async () => {
      try {
        const res = await api("/api/weekly/start", {
          method: "POST",
          body: JSON.stringify({
            cet: $("input-cet-path").value.trim(),
            collins: $("input-collins-path").value.trim(),
            batch: $("input-batch").value.trim(),
            concurrency: Number($("range-concurrency").value),
            max_example_chars: Number($("range-max-chars").value),
            no_review: $("chk-no-review").checked,
            merge: $("chk-auto-merge").checked,
          }),
        });
        state.activeBatch = res.batch;
        $("input-batch").value = res.batch;
        if (state.bootstrap) state.bootstrap.job = res;
        renderWeeklyBatchState();
        startJobPolling();
      } catch (err) {
        toast(err.message, "error");
      }
    };

    const runResume = async () => {
      const batch = $("input-batch").value.trim() || state.activeBatch;
      try {
        const res = await api("/api/weekly/resume", {
          method: "POST",
          body: JSON.stringify({
            batch,
            merge: $("chk-auto-merge").checked,
            max_example_chars: Number($("range-max-chars").value),
          }),
        });
        state.activeBatch = res.batch;
        if (state.bootstrap) state.bootstrap.job = res;
        renderWeeklyBatchState();
        startJobPolling();
      } catch (err) {
        toast(err.message, "error");
      }
    };

    $("btn-resume-weekly").onclick = runResume;
    $("btn-review-finish-build").onclick = async () => {
      const b = state.reviewData?.batch || state.activeBatch;
      if (b) {
        state.activeBatch = b;
        $("input-batch").value = b;
      }
      switchTab("weekly");
      await runResume();
    };

    $("btn-goto-review").onclick = () => {
      const batch = state.activeBatch || $("input-batch").value.trim();
      if (batch) $("review-batch-select").value = batch;
      switchTab("review");
    };

    $("btn-open-output").onclick = async () => {
      if (!state.lastArtifacts?.output_dir) return;
      try {
        await api("/api/open-path", { method: "POST", body: JSON.stringify({ path: state.lastArtifacts.output_dir }) });
      } catch (err) {
        toast(err.message, "error");
      }
    };

    $("btn-view-report").onclick = () => {
      if (!state.lastArtifacts?.report_md) { toast("暂无运行报告", "error"); return; }
      openModal(
        `运行报告 · ${state.lastArtifacts.batch}`,
        `<pre class="log-body" style="max-height:60vh">${esc(state.lastArtifacts.report_md)}</pre>`,
        [{ text: "关闭", cls: "btn-primary", onClick: (c) => c() }]
      );
    };

    $("btn-merge-now").onclick = () => {
      const batch = state.activeBatch || state.lastArtifacts?.batch;
      if (batch) openMergeModal(batch);
    };

    $("btn-clear-log").onclick = () => { $("weekly-log").textContent = "等待任务启动…"; };

    /* Review Studio Events */
    $("review-batch-select").onchange = (e) => loadReviewBatch(e.target.value);
    $("review-word-search").oninput = (e) => { state.reviewSearch = e.target.value; renderReviewWorkspace(); };
    document.querySelectorAll("#review-filter-group .seg-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll("#review-filter-group .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.reviewFilter = btn.dataset.filter;
        const list = filteredReviewItems();
        if (!list.some((i) => i.word === state.selectedWord)) state.selectedWord = list[0]?.word || "";
        renderReviewWorkspace();
      };
    });
    document.querySelectorAll("#review-preview-mode .seg-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll("#review-preview-mode .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.previewMode = btn.dataset.pmode;
        $("rev-split-view").classList.toggle("hidden", state.previewMode !== "split");
        $("rev-flip-view").classList.toggle("hidden", state.previewMode !== "flip");
      };
    });
    $("rev-flip-card").onclick = () => $("rev-flip-card").classList.toggle("flipped");
    $("rev-meaning-input").oninput = () => {
      clearTimeout(state.previewTimer);
      state.previewTimer = setTimeout(() => {
        const item = filteredReviewItems().find((i) => i.word === state.selectedWord);
        updateLiveCardPreview(item);
      }, 140);
    };
    $("btn-rev-prev").onclick = () => stepReviewWord(-1);
    $("btn-rev-next").onclick = () => stepReviewWord(1);

    $("btn-act-approve").onclick = () => submitReviewDecision("approve");
    $("btn-act-change").onclick = () => {
      const meaning = $("rev-meaning-input").value.trim();
      if (!state.selectedExampleId) { toast("请先选择一条候选例句。", "error"); return; }
      if (!meaning) { toast("主卡词义不能为空。", "error"); return; }
      submitReviewDecision("change", {
        primary_example_id: state.selectedExampleId,
        primary_meaning: meaning,
        drop_supplement: $("rev-drop-supp").checked,
        supplement_example_id: $("rev-supp-example").value || null,
        supplement_meaning: $("rev-supp-meaning").value.trim() || null,
      });
    };
    $("btn-act-fallback").onclick = triggerFallbackModal;
    $("btn-act-defer").onclick = () => submitReviewDecision("defer");
    $("btn-act-skip").onclick = () => submitReviewDecision("skip");

    /* Keyboard shortcuts (safe against input typing & modals) */
    document.addEventListener("keydown", (e) => {
      if (state.tab !== "review" || state.prefs.shortcuts !== "on") return;
      if (!$("modal-backdrop").classList.contains("hidden")) return;
      const tag = (e.target?.tagName || "").toLowerCase();
      if (["input", "textarea", "select"].includes(tag)) return;
      const key = e.key.toLowerCase();
      if (key === "a") $("btn-act-approve").click();
      else if (key === "c") $("btn-act-change").click();
      else if (key === "f") $("btn-act-fallback").click();
      else if (key === "d") $("btn-act-defer").click();
      else if (key === "s") $("btn-act-skip").click();
      else if (key === "n") stepReviewWord(1);
      else if (key === "p") stepReviewWord(-1);
    });

    /* Notebook & Words Events */
    $("btn-nb-add").onclick = async () => {
      try {
        const res = await api("/api/notebook/add", {
          method: "POST",
          body: JSON.stringify({ words: $("nb-add-input").value }),
        });
        $("nb-add-input").value = "";
        toast(`已加入 ${res.added.length} 个词（已存在 ${res.existing.length} 个）`, "ok");
        refreshNotebook();
        refreshBootstrap(true);
      } catch (err) {
        toast(err.message, "error");
      }
    };
    document.querySelectorAll("#nb-filter-group .seg-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll("#nb-filter-group .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.nbStatus = btn.dataset.nbstatus;
        refreshNotebook();
      };
    });
    $("btn-nb-refresh").onclick = refreshNotebook;
    const triggerNbProcess = async (resume) => {
      try {
        const res = await api("/api/notebook/process", {
          method: "POST",
          body: JSON.stringify({
            batch: $("nb-proc-batch").value.trim(),
            concurrency: Number($("nb-proc-conc").value || 10),
            force: $("nb-proc-force").checked,
            no_review: $("nb-proc-noreview").checked,
            retry_failed: $("nb-proc-retry").checked,
            resume,
          }),
        });
        if (state.bootstrap) state.bootstrap.job = res;
        startJobPolling();
        toast("已启动生词本后台处理，可在工作台或稍后刷新查看进度。", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("btn-nb-process").onclick = () => triggerNbProcess(false);
    $("btn-nb-resume").onclick = () => triggerNbProcess(true);
    $("btn-words-import").onclick = async () => {
      try {
        const res = await api("/api/words/import", {
          method: "POST",
          body: JSON.stringify({
            csv: $("input-words-path").value.trim(),
            batch: $("words-batch").value.trim(),
            no_review: $("words-noreview").checked,
            force: $("words-force").checked,
          }),
        });
        if (state.bootstrap) state.bootstrap.job = res;
        startJobPolling();
        toast("已启动纯单词表制卡任务。", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    };

    /* Corpus & Lookup Events */
    $("btn-lookup").onclick = doLookup;
    $("lookup-input").onkeydown = (e) => { if (e.key === "Enter") doLookup(); };
    $("btn-lookup-add-nb").onclick = async () => {
      if (!state.lastLookupWord) return;
      await api("/api/notebook/add", { method: "POST", body: JSON.stringify({ words: [state.lastLookupWord] }) });
      toast(`已将 ${state.lastLookupWord} 加入生词本`, "ok");
      refreshBootstrap(true);
    };
    $("btn-corpus-inspect").onclick = async () => {
      try {
        const rep = await api("/api/corpus/inspect", { method: "POST", body: "{}" });
        toast(`探查完成：发现 ${rep.sources?.length || 0} 本词典`, rep.ok ? "ok" : "error");
        refreshCorpus();
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("btn-corpus-build").onclick = async () => {
      try {
        const res = await api("/api/corpus/build", { method: "POST", body: "{}" });
        if (state.bootstrap) state.bootstrap.job = res;
        startJobPolling();
        toast("已开始编译本地词典 SQLite 语料库…", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    };

    /* Exports & Master Events */
    document.querySelectorAll("#exports-subtabs .seg-btn").forEach((btn) => {
      btn.onclick = () => {
        document.querySelectorAll("#exports-subtabs .seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.exportsSubtab = btn.dataset.subtab;
        $("subview-batches").classList.toggle("hidden", state.exportsSubtab !== "batches");
        $("subview-master").classList.toggle("hidden", state.exportsSubtab !== "master");
        $("subview-deferred").classList.toggle("hidden", state.exportsSubtab !== "deferred");
        $("master-search-input").classList.toggle("hidden", state.exportsSubtab !== "master");
        refreshExportsTab();
      };
    });
    $("master-search-input").oninput = () => refreshExportsTab();
    $("btn-exports-refresh").onclick = refreshExportsTab;

    /* Settings & Doctor Events */
    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.onclick = () => {
        const p = PRESETS[btn.dataset.preset];
        if (!p) return;
        $("cfg-base-url").value = p.base_url;
        $("cfg-model").value = p.model;
        $("cfg-max-tokens").value = p.max_tokens;
        toast(`已填充 ${btn.textContent} 预设，填入密钥后点「保存配置」生效。`, "ok");
      };
    });
    $("btn-toggle-key").onclick = () => {
      const inp = $("cfg-api-key");
      inp.type = inp.type === "password" ? "text" : "password";
    };
    $("btn-save-settings").onclick = async () => {
      try {
        const res = await api("/api/settings/save", {
          method: "POST",
          body: JSON.stringify({
            llm_base_url: $("cfg-base-url").value.trim(),
            llm_api_key: $("cfg-api-key").value.trim() || null,
            llm_model: $("cfg-model").value.trim(),
            llm_max_tokens: $("cfg-max-tokens").value.trim(),
            llm_timeout_seconds: $("cfg-timeout").value.trim(),
            llm_max_retries: $("cfg-retries").value.trim(),
            max_example_chars: $("cfg-max-chars").value.trim(),
            llm_json_mode: $("cfg-json-mode").checked,
          }),
        });
        $("cfg-api-key").value = "";
        state.userAdjustedMaxChars = false;
        fillSettingsForm(res.settings, res.doctor);
        await refreshBootstrap(true);
        toast("配置已保存至数据目录 .env", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("btn-test-llm").onclick = async () => {
      try {
        toast("正在测试大模型连通性…");
        const res = await api("/api/settings/test-llm", { method: "POST", body: "{}" });
        toast(`${res.model} ${res.message}`, "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("btn-pick-home").onclick = async () => {
      try {
        const res = await api("/api/pick-file", { method: "POST", body: JSON.stringify({ kind: "dir" }) });
        if (res.path) $("cfg-home-path").value = res.path;
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("btn-switch-home").onclick = async () => {
      try {
        await api("/api/home/switch", {
          method: "POST",
          body: JSON.stringify({ home: $("cfg-home-path").value.trim(), initialize: true }),
        });
        state.activeBatch = "";
        await refreshBootstrap(false);
        toast("已切换并加载新数据目录。", "ok");
      } catch (err) {
        toast(err.message, "error");
      }
    };
    $("btn-init-home").onclick = async () => {
      await api("/api/home/init", { method: "POST", body: "{}" });
      await refreshBootstrap(true);
      toast("数据目录初始化完成。", "ok");
    };
    $("btn-open-home").onclick = async () => {
      await api("/api/open-path", { method: "POST", body: JSON.stringify({ path: state.bootstrap.home }) });
    };
    $("btn-refresh-doctor").onclick = refreshDoctor;
  }

  async function init() {
    applyPrefs();
    setupDropzones();
    bindEvents();
    try {
      await refreshBootstrap(false);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  init();
})();
