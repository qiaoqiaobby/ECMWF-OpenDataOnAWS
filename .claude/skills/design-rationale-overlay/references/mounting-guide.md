# 接入指南

这份文档只在"首次安装"（SKILL.md 第二步）时需要查阅，日常补充标注内容不需要看这里。

## 第一步：判断项目类型，决定文件放在哪

| 项目类型 | 判断方法 | `design-rationale/` 放在哪 | 页面外壳文件 |
| --- | --- | --- | --- |
| 纯静态 HTML（单文件或几个 HTML 文件，没有构建流程） | 项目根目录能直接找到 `.html` 文件，没有 `package.json`，或者 `package.json` 里没有构建脚本 | 跟 HTML 文件同级，或项目根目录 | 对应的 `.html` 文件本身 |
| Vite / Create React App / Vue CLI 等有构建流程的前端项目 | 有 `package.json`，能看到 `vite.config.*` / `webpack.config.*` / `react-scripts` 等构建工具 | 静态资源目录（通常是 `public/`），构建时会原样拷贝到产物里，不需要经过打包处理 | `public/index.html`（或框架对应的入口 HTML） |
| Next.js | 有 `next.config.*`，`app/` 或 `pages/` 目录结构 | `public/design-rationale/` | 根布局文件（`app/layout.tsx` 或 `pages/_document.tsx`），用 `<link>` / `<script>` 标签直接引入，不要把 `overlay.js` 改写成 React 组件——它就是一段独立运行的原生脚本，没有必要引入框架依赖 |
| 其他框架（Nuxt、SvelteKit 等） | 找项目自己文档里"静态资源目录"的约定 | 项目约定的静态资源目录（通常也叫 `public/` 或 `static/`） | 对应的根 HTML 模板 |

**判断不确定时**：直接问用户"这个项目有没有单独的静态资源目录，构建时会原样拷贝那种？"，比自己瞎猜更可靠。

## 第二步：接入标签

不管项目类型，接入方式都一样——三行标签，顺序不能变（配置文件要在引擎脚本之前加载）：

```html
<link rel="stylesheet" href="/design-rationale/overlay.css">
<script src="/design-rationale/annotations.config.js"></script>
<script src="/design-rationale/overlay.js" defer></script>
```

路径开头的 `/` 要不要加、要不要写相对路径，根据项目实际的静态资源访问方式调整。

## 第三步：判断开发/生产环境，决定要不要包一层条件

这一步是为了避免真实用户在生产环境里看到这层评审专用的标注功能。按项目类型选一种方式：

**纯静态 HTML / 本身就是设计原型**：不需要处理，直接常驻显示是对的——这类项目往往就是专门做出来给设计团队看的，本来就不会有"真实用户"这个概念。

**Vite / CRA 项目（构建时会区分 dev/build）**：可以让接入逻辑只在开发模式下执行，比如在应用入口用环境变量判断后再动态插入这三个标签，或者更简单地——只在本地开发服务器用的那份 HTML 模板里保留这三行，构建生产包时用的模板里去掉。具体做法取决于项目现有的构建配置，接入前先看一眼项目里有没有已经区分 dev/prod 的 HTML 模板或环境变量（常见的是 `import.meta.env.DEV` 或 `process.env.NODE_ENV`），沿用项目已有的判断方式，不要另起一套。

**Next.js / 有服务端渲染能力的项目**：在根布局里用 `process.env.NODE_ENV !== 'production'` 包一层条件，只在非生产环境渲染这三行标签。

**项目没有区分环境、又不想在生产环境常驻显示**：退而求其次，用一个 URL 查询参数控制，比如约定只有带上 `?showDesignRationale=1` 打开页面时才加载这三行标签，正常访问不受影响。`overlay.js` 自己不做这个判断——是否加载这几行标签，由接入的一方决定。

## 常见问题

**引擎文件要不要提交到代码仓库？** 要。它跟项目里其他源文件一样正常提交、正常 code review，不需要额外的同步机制——这正是"跟着系统发版"的意思。

**能不能同时装在多个项目里？** 可以，`assets/` 三个文件是完全独立的，互相之间没有依赖，每个项目各自维护自己的 `annotations.config.js`。

**必须叫 `design-rationale` 这个目录名吗？** 不是硬性要求，跟着项目现有的目录命名习惯走就行，改了名字记得把接入标签里的路径也一起改。
