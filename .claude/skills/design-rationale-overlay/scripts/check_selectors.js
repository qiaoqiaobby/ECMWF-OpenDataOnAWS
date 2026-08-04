#!/usr/bin/env node
/*
  选择器自检脚本（启发式，非严格 CSS 引擎）
  ------------------------------------------------------------
  用途：界面改动之后，粗略检查一下 annotations.config.js 里的
  选择器是不是还能在页面源码里找到，帮忙抓出明显失效的标注。

  局限（务必知道）：
  - 只能处理最简单的几种选择器：#id、.class、[attr]、[attr="value"]
  - 不支持组合选择器（比如 .a .b、.a > .b、:hover 这类伪类）——
    遇到这些会标记为"需要手动确认"，不是判定失败
  - 只是对静态源码文本做正则匹配，如果元素是由 JS 在运行时才
    渲染出来的（常见于 React/Vue 组件），这里大概率会误报"没找到"——
    这种情况本来就超出这个脚本能处理的范围，看到误报不用惊慌，
    人工确认一下就好

  用法：
    node check_selectors.js <annotations.config.js 路径> <要检查的 HTML/源码文件路径...>

  示例：
    node scripts/check_selectors.js design-rationale/annotations.config.js public/index.html
*/

const fs = require("fs");
const path = require("path");
const vm = require("vm");

function loadConfig(configPath) {
  const code = fs.readFileSync(configPath, "utf8");
  const sandboxWindow = {};
  const context = { window: sandboxWindow, console: console };
  vm.createContext(context);
  try {
    vm.runInContext(code, context, { filename: configPath });
  } catch (err) {
    console.error("配置文件解析失败：" + err.message);
    process.exit(1);
  }
  const cfg = sandboxWindow.__DESIGN_RATIONALE__;
  if (!cfg || !Array.isArray(cfg.items)) {
    console.error("没有在配置文件里找到 window.__DESIGN_RATIONALE__.items");
    process.exit(1);
  }
  return cfg.items;
}

function checkSelectorAgainstSource(selector, source) {
  var m;

  // #id
  m = /^#([\w-]+)$/.exec(selector);
  if (m) {
    var idPattern = new RegExp('id\\s*=\\s*["\']' + m[1] + '["\']');
    return idPattern.test(source) ? "OK" : "MISSING";
  }

  // .class
  m = /^\.([\w-]+)$/.exec(selector);
  if (m) {
    var classPattern = new RegExp(
      'class\\s*=\\s*["\'][^"\']*\\b' + m[1] + '\\b[^"\']*["\']'
    );
    return classPattern.test(source) ? "OK" : "MISSING";
  }

  // [attr="value"]
  m = /^\[([\w-]+)=["']?([^"'\]]+)["']?\]$/.exec(selector);
  if (m) {
    var attrValPattern = new RegExp(
      m[1] + '\\s*=\\s*["\']' + m[2].replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + '["\']'
    );
    return attrValPattern.test(source) ? "OK" : "MISSING";
  }

  // [attr]
  m = /^\[([\w-]+)\]$/.exec(selector);
  if (m) {
    var attrPattern = new RegExp(m[1] + "\\s*=");
    return attrPattern.test(source) ? "OK" : "MISSING";
  }

  return "UNSUPPORTED";
}

function main() {
  var args = process.argv.slice(2);
  if (args.length < 2) {
    console.log(
      "用法：node check_selectors.js <config路径> <要检查的源码文件路径...>"
    );
    process.exit(1);
  }
  var configPath = path.resolve(args[0]);
  var sourceFiles = args.slice(1).map(function (p) {
    return path.resolve(p);
  });

  var items = loadConfig(configPath);
  var sources = sourceFiles.map(function (p) {
    return fs.readFileSync(p, "utf8");
  });
  var combinedSource = sources.join("\n");

  console.log("检查 " + items.length + " 条标注，对照 " + sourceFiles.length + " 个源文件\n");

  var missing = 0,
    unsupported = 0;

  items.forEach(function (item) {
    var result = checkSelectorAgainstSource(item.selector, combinedSource);
    var mark = result === "OK" ? "✓" : result === "MISSING" ? "✗" : "?";
    console.log(
      mark + "  " + item.id + "   [" + item.selector + "]   " + result
    );
    if (result === "MISSING") missing++;
    if (result === "UNSUPPORTED") unsupported++;
  });

  console.log("");
  if (missing > 0) {
    console.log(
      missing + " 条明显找不到对应元素，可能已经过期，需要更新或删除。"
    );
  }
  if (unsupported > 0) {
    console.log(
      unsupported +
        " 条用了这个脚本处理不了的选择器写法（组合选择器等），需要人工确认。"
    );
  }
  if (missing === 0 && unsupported === 0) {
    console.log("这次检查范围内，选择器看起来都还对得上。");
  }
}

main();
