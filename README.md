# learn-vue

基于 Vue 3 + TypeScript + Vite 的 Pinia 计数器面板，用于练习组合式 API、状态管理与单元测试。

## 功能

- 计数范围 0–100，展示双倍数值与进度条
- 自定义步长（1–10），非法输入即时提示并拦截
- 到达上下限时禁用对应按钮，历史记录按**实际增量**记账（如 95 + 步长 10 记为 `+5 → 100`）
- 操作历史最多保留 10 条，支持一键清空
- 计数与操作历史一并写入 `localStorage`，存储不可用时静默降级
- 全局快捷键：`+` 增加、`-` 减少、`0` 重置

## 技术栈

Vue 3 · Pinia · Vue Router · TypeScript · Vite · Vitest + jsdom · ESLint + oxlint · Prettier

## 环境要求

- Node.js `^22.18.0 || >=24.12.0`（`.nvmrc` 指向 24，推荐 `nvm use`）
- pnpm 10

## 开始

```sh
nvm use
pnpm install
pnpm dev
```

## 常用脚本

| 命令                | 说明                                                  |
| ------------------- | ----------------------------------------------------- |
| `pnpm dev`          | 启动开发服务器（HMR）                                 |
| `pnpm build`        | 类型检查 + 生产构建                                   |
| `pnpm preview`      | 预览构建产物                                          |
| `pnpm type-check`   | `vue-tsc --build`                                     |
| `pnpm test:unit`    | Vitest（watch 模式），`pnpm test:unit --run` 只跑一次 |
| `pnpm lint`         | 依次执行 oxlint 与 ESLint 并自动修复                  |
| `pnpm format`       | Prettier 格式化 `src/`、`tests/`、`.github/`          |
| `pnpm format:check` | 仅校验格式，不写入                                    |

## 目录结构

```
src/
├── components/counter/   # 纯受控展示组件（CounterDisplay / CounterControls / CounterHistory）
├── composables/          # useCounterPanel：步长输入校验、按钮编排、全局快捷键
├── stores/counter.ts     # 状态、边界钳制、历史与 localStorage 持久化
├── views/HomeView.vue    # 页面布局
└── assets/               # base.css / main.css
tests/                    # 单测，目录结构与 src 镜像
.github/workflows/ci.yml  # CI 流水线
```

## 测试

测试统一放在 `tests/`（不再放在 `src/**/__tests__`），由 [vitest.config.ts](./vitest.config.ts) 的 `include: ['tests/**/*.spec.ts']` 收集。`tests/helpers/counter-test-utils.ts` 负责每个用例前清空 `localStorage` 并换用全新的 Pinia 实例，避免状态串扰。

## 持续集成

`.github/workflows/ci.yml` 在**任意分支 push** 以及**向 `main` 提 PR** 时触发，同一 ref 的新提交会取消上一次运行，依次执行：

`oxlint` → `eslint` → `prettier --check` → `vue-tsc` → `vitest run` → `vite build`

Node 版本由 `.nvmrc` 提供，包管理器与锁文件通过 pnpm 10 + `--frozen-lockfile` 保证一致。

## 推荐 IDE 配置

[VS Code](https://code.visualstudio.com/) + [Vue (Official)](https://marketplace.visualstudio.com/items?itemName=Vue.volar)（并禁用 Vetur）。TypeScript 无法直接解析 `.vue` 的类型信息，因此类型检查使用 `vue-tsc` 而非 `tsc`。
