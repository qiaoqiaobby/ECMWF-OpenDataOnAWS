/*
  设计依据配置
  ------------------------------------------------------------
  这是内容文件，不是引擎——编辑这个文件就能调整标注，
  不需要碰 overlay.js / overlay.css。

  首次安装时：把这个文件复制到项目里的
  design-rationale/annotations.config.js，
  删掉下面这三条示例，换成这个项目自己的标注。

  这个文件跟项目里其他源代码一样正常提交、正常参与 code review，
  跟着项目一起发版——这正是它要解决的问题：标注内容和界面一起演进，
  不是评审用完就扔掉的一次性素材。
*/

window.__DESIGN_RATIONALE__ = {
  // 只是展示信息，标注层本身不强依赖这个字段
  framework: "施耐德曼八大黄金法则 · 尼尔森十大启发式原则",

  items: [
    // ------- 以下三条是示例，接入真实项目时请删除并替换 -------
    {
      id: "example-status-visibility",
      // selector：优先用现成的 id；没有的话给目标元素加一个专门的 data-dr 属性
      selector: "#example-status-bar",
      // principles：一条或多条，取值范围 S1-S8（施耐德曼）/ N1-N10（尼尔森），
      // 具体定义见 skill 的 references/principles.md
      principles: ["N1"],
      title: "系统状态可见性",
      // rationale：一到两句话，说清楚这个具体项目里、这个具体设计解决了什么问题，
      // 不要写成"这样做符合 N1"这种同义反复
      rationale:
        "示例：一直显示上一次检查的时间和下一次检查还有多久，让用户不用猜信息是不是最新的。",
    },
    {
      id: "example-error-prevention",
      selector: '[data-dr="example-draft-card"]',
      principles: ["S5", "N5"],
      title: "预防错误",
      rationale:
        "示例：AI 生成、还没人确认的内容用虚线边框和明显的标签区分出来，防止被当成已经确认的结论直接使用。",
    },
    {
      id: "example-user-control",
      selector: "#example-subscribe-entry",
      principles: ["S7"],
      title: "用户自己说了算",
      rationale:
        "示例：关注哪些内容由用户自己决定和调整，不是系统单方面推送什么就看什么。",
    },
  ],
};
