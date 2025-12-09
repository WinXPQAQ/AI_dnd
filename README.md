# AI DnD Engine

## 1. 项目变更摘要 (Modernization Summary)
本项目已从单文件脚本重构为标准的 **前后端分离 (Client-Server)** 架构：

*   **目录重构**:
    *   `backend/`: 核心 Python 代码（Flask + GameEngine）。
    *   `frontend/`: 全新 React + Vite + TypeScript 前端。
    *   `docs/`: 旧文档和资源。
*   **前端升级**:
    *   使用 **React** 替代了原有的 HTML 模板。
    *   设计风格升级为 **Dark Fantasy (暗黑奇幻)**。
    *   引入 **Vite** 开发服务器，支持热更新。

## 2. 快速启动 (How to Run)
你需要同时启动**后端**和**前端**服务。

### 第一步：启动后端 (Backend)
负责运行游戏逻辑和 LLM 交互。

```powershell
cd backend/app
python main.py
```
*   后端服务将运行在 `http://127.0.0.1:5000`。

### 第二步：启动前端 (Frontend)
负责 UI 展示。

```powershell
cd frontend
npm run dev
```
*   前端开发服务将运行在 `http://localhost:5173`。

### 第三步：开始游戏
打开浏览器访问 [http://localhost:5173](http://localhost:5173)，点击界面中央的 **"Start New Session"** 即可开始。

---

## 调试说明 (Debugging)
*   **前端调试**: 使用 Chrome 开发者工具 (F12)。
*   **后端调试**: 后端日志会直接输出在终端中。
*   **API 文档**: 主要 API 端点在 `backend/app/main.py` 中定义。
