/*
  设计依据标注层 · 引擎脚本
  ------------------------------------------------------------
  这是引擎的一部分，正常情况下不需要项目自己改。
  内容（标注哪个元素、写什么理由）全部来自
  design-rationale/annotations.config.js 里的 window.__DESIGN_RATIONALE__，
  这个脚本只负责把那份配置渲染出来。

  依赖：无。纯原生 JS，不需要构建、不需要任何第三方库。
  加载顺序要求：annotations.config.js 必须在这个文件之前加载。

  对外暴露一个很小的接口，方便宿主页面自己控制：
    window.DesignRationale.show()     打开标注层
    window.DesignRationale.hide()     关闭标注层
    window.DesignRationale.toggle()   切换
    window.DesignRationale.refresh()  配置内容变了之后手动重新渲染
*/
(function () {
  "use strict";

  var STATE = { active: false, items: [], mounted: false };

  function getConfig() {
    var cfg = window.__DESIGN_RATIONALE__;
    if (!cfg || !Array.isArray(cfg.items)) {
      console.warn(
        "[design-rationale] 没有找到 window.__DESIGN_RATIONALE__.items，" +
        "请确认 annotations.config.js 已经在 overlay.js 之前加载。"
      );
      return [];
    }
    return cfg.items;
  }

  /* ---------------- DOM 结构（只创建一次） ---------------- */

  var badgeLayer, callout, calloutCode, calloutTitle, calloutText, calloutClose;
  var drawer, drawerBackdrop, drawerList, drawerClose, drawerFab;
  var hostToggleEls = [];
  var defaultToggleFab = null;

  function buildChrome() {
    if (STATE.mounted) return;
    STATE.mounted = true;

    // 徽标层
    badgeLayer = document.createElement("div");
    badgeLayer.id = "dr-badge-layer";
    document.body.appendChild(badgeLayer);

    // 说明弹层（全局共用一个，内容动态替换）
    callout = document.createElement("div");
    callout.className = "dr-callout";
    callout.innerHTML =
      '<button class="dr-close" aria-label="关闭">\u2715</button>' +
      '<div class="dr-code"></div>' +
      '<div class="dr-title"></div>' +
      '<div class="dr-text"></div>';
    document.body.appendChild(callout);
    calloutCode = callout.querySelector(".dr-code");
    calloutTitle = callout.querySelector(".dr-title");
    calloutText = callout.querySelector(".dr-text");
    calloutClose = callout.querySelector(".dr-close");
    calloutClose.addEventListener("click", closeCallout);
    document.addEventListener("click", function (e) {
      if (
        callout.classList.contains("dr-open") &&
        !callout.contains(e.target) &&
        !e.target.classList.contains("dr-badge")
      ) {
        closeCallout();
      }
    });

    // 抽屉 + 遮罩 + 打开按钮
    drawerBackdrop = document.createElement("div");
    drawerBackdrop.className = "dr-drawer-backdrop";
    document.body.appendChild(drawerBackdrop);

    drawer = document.createElement("aside");
    drawer.className = "dr-drawer";
    drawer.innerHTML =
      '<div class="dr-drawer-head">' +
      "<div>" +
      "<h3>设计依据</h3>" +
      "<p>施耐德曼八大黄金法则 · 尼尔森十大启发式原则</p>" +
      "</div>" +
      '<button class="dr-drawer-close" aria-label="关闭">\u2715</button>' +
      "</div>" +
      '<div class="dr-drawer-list"></div>';
    document.body.appendChild(drawer);
    drawerList = drawer.querySelector(".dr-drawer-list");
    drawerClose = drawer.querySelector(".dr-drawer-close");
    drawerClose.addEventListener("click", closeDrawer);
    drawerBackdrop.addEventListener("click", closeDrawer);

    drawerFab = document.createElement("button");
    drawerFab.className = "dr-drawer-fab";
    drawerFab.type = "button";
    document.body.appendChild(drawerFab);
    drawerFab.addEventListener("click", openDrawer);

    // 开关：优先用宿主页面自己放的 [data-dr-toggle]，没有就注入默认悬浮开关
    hostToggleEls = Array.prototype.slice.call(
      document.querySelectorAll("[data-dr-toggle]")
    );
    if (hostToggleEls.length) {
      hostToggleEls.forEach(function (el) {
        if (el.tagName === "INPUT" && el.type === "checkbox") {
          el.addEventListener("change", function () {
            setActive(el.checked);
          });
        } else {
          el.addEventListener("click", function () {
            setActive(!STATE.active);
          });
        }
      });
    } else {
      defaultToggleFab = document.createElement("button");
      defaultToggleFab.type = "button";
      defaultToggleFab.className = "dr-toggle-fab";
      defaultToggleFab.innerHTML =
        '<span class="dr-dot"></span><span>显示设计依据</span>';
      document.body.appendChild(defaultToggleFab);
      defaultToggleFab.addEventListener("click", function () {
        setActive(!STATE.active);
      });
    }

    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        closeDrawer();
        closeCallout();
      }
    });
    window.addEventListener("resize", function () {
      requestAnimationFrame(positionBadges);
    });
    window.addEventListener(
      "scroll",
      function () {
        requestAnimationFrame(positionBadges);
      },
      { passive: true }
    );
  }

  /* ---------------- 徽标渲染与定位 ---------------- */

  function renderBadges() {
    badgeLayer.innerHTML = "";
    STATE.items = getConfig();

    STATE.items.forEach(function (item, index) {
      var target;
      try {
        target = document.querySelector(item.selector);
      } catch (err) {
        console.warn(
          "[design-rationale] 选择器写法有问题：" + item.id + " → " + item.selector
        );
        return;
      }
      if (!target) {
        console.warn(
          "[design-rationale] 没找到对应元素，标注可能已经过期：" +
            item.id +
            " → " +
            item.selector
        );
        return;
      }
      var badge = document.createElement("div");
      badge.className = "dr-badge";
      badge.setAttribute("data-dr-id", item.id);
      badge.setAttribute("role", "button");
      badge.setAttribute("tabindex", "0");
      badge.setAttribute(
        "aria-label",
        "设计依据 " + (index + 1) + "：" + (item.title || "")
      );
      badge.textContent = String(index + 1);
      badge.addEventListener("click", function () {
        openCallout(item, index, badge);
      });
      badge.addEventListener("keydown", function (e) {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openCallout(item, index, badge);
        }
      });
      badge._drTarget = target;
      badgeLayer.appendChild(badge);
    });

    positionBadges();
  }

  function positionBadges() {
    if (!STATE.active) return;
    Array.prototype.forEach.call(badgeLayer.children, function (badge) {
      var target = badge._drTarget;
      if (!target || !document.body.contains(target)) return;
      var r = target.getBoundingClientRect();
      badge.style.top = Math.max(14, r.top) + "px";
      badge.style.left = Math.min(window.innerWidth - 14, r.right) + "px";
    });
  }

  /* ---------------- 说明弹层 ---------------- */

  function openCallout(item, index, badgeEl) {
    var already =
      callout.classList.contains("dr-open") &&
      callout.getAttribute("data-dr-id") === item.id;
    if (already) {
      closeCallout();
      return;
    }
    calloutCode.textContent = (item.principles || []).join(" / ");
    calloutTitle.textContent = item.title || "";
    calloutText.textContent = item.rationale || "";
    callout.setAttribute("data-dr-id", item.id);

    var r = badgeEl.getBoundingClientRect();
    var top = r.bottom + 10;
    var left = r.left - 260;
    if (left < 12) left = r.left;
    if (top + 160 > window.innerHeight) top = r.top - 170;
    callout.style.top = top + "px";
    callout.style.left =
      Math.max(12, Math.min(left, window.innerWidth - 292)) + "px";
    callout.classList.add("dr-open");

    Array.prototype.forEach.call(badgeLayer.children, function (b) {
      b.classList.remove("dr-on");
    });
    badgeEl.classList.add("dr-on");
  }

  function closeCallout() {
    callout.classList.remove("dr-open");
    Array.prototype.forEach.call(badgeLayer.children, function (b) {
      b.classList.remove("dr-on");
    });
  }

  /* ---------------- 抽屉 ---------------- */

  function renderDrawerList() {
    drawerList.innerHTML = "";
    STATE.items.forEach(function (item, index) {
      var el = document.createElement("button");
      el.className = "dr-drawer-item";
      el.innerHTML =
        '<span class="dr-num">' +
        (index + 1) +
        "</span>" +
        "<span>" +
        '<span class="dr-code">' +
        (item.principles || []).join(" / ") +
        "</span><br>" +
        '<span class="dr-title">' +
        (item.title || "") +
        "</span>" +
        '<div class="dr-desc">' +
        (item.rationale || "") +
        "</div>" +
        "</span>";
      el.addEventListener("click", function () {
        jumpTo(item, index);
      });
      drawerList.appendChild(el);
    });
    drawerFab.innerHTML =
      "查看全部设计依据 " +
      '<span class="dr-n">' +
      STATE.items.length +
      "</span>";
  }

  function jumpTo(item, index) {
    setActive(true);
    var target = document.querySelector(item.selector);
    if (!target) return;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    setTimeout(function () {
      positionBadges();
      target.classList.add("dr-flash");
      setTimeout(function () {
        target.classList.remove("dr-flash");
      }, 1300);
      var badgeEl = badgeLayer.querySelector('[data-dr-id="' + item.id + '"]');
      if (badgeEl) openCallout(item, index, badgeEl);
    }, 420);
  }

  function openDrawer() {
    setActive(true);
    drawer.classList.add("dr-open");
    drawerBackdrop.classList.add("dr-open");
  }
  function closeDrawer() {
    drawer.classList.remove("dr-open");
    drawerBackdrop.classList.remove("dr-open");
  }

  /* ---------------- 开关状态 ---------------- */

  function setActive(v) {
    STATE.active = v;
    document.body.classList.toggle("dr-show", v);
    hostToggleEls.forEach(function (el) {
      if (el.tagName === "INPUT" && el.type === "checkbox") el.checked = v;
    });
    if (defaultToggleFab) defaultToggleFab.classList.toggle("dr-active", v);
    if (v) {
      positionBadges();
    } else {
      closeCallout();
    }
  }

  /* ---------------- 初始化 ---------------- */

  function init() {
    buildChrome();
    renderBadges();
    renderDrawerList();
  }

  function refresh() {
    renderBadges();
    renderDrawerList();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }

  window.DesignRationale = {
    show: function () {
      setActive(true);
    },
    hide: function () {
      setActive(false);
    },
    toggle: function () {
      setActive(!STATE.active);
    },
    refresh: refresh,
  };
})();
