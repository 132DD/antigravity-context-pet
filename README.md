# antigravity-context-pet

一个专为 **Google Antigravity** 打造的 Windows 桌面萌系猫娘悬浮挂件与实时上下文监控面板。  
A floating Windows desktop chibi catgirl pet & real-time context/token monitor for Google Antigravity — featuring edge auto-docking, half-tuck peeking, live cache hit rate, and `tok/s` telemetry.

---

## ✨ 立绘预览 / Sprite Preview

| 哄睡 / 贴边半藏 (`idle.png`) | 睡眠按压 / 不耐烦 (`idle_press.png`) | 唤醒 / 炸毛哈气 (`hiss.png`) | 哈气按压 / 委屈闭嘴 (`hiss_press.png`) |
| :---: | :---: | :---: | :---: |
| <img src="assets/idle.png" width="160" alt="Idle Sleeping Sprite" /> | <img src="assets/idle_press.png" width="160" alt="Idle Press Annoyed Sprite" /> | <img src="assets/hiss.png" width="160" alt="Awake Hissing Sprite" /> | <img src="assets/hiss_press.png" width="160" alt="Hiss Press Aggrieved Sprite" /> |

---

## 🚀 核心特性 / Features

- **高帧率逐像素透明桌面桌宠（Win32 Layered Window）**
  - 基于 `UpdateLayeredWindow` + `DIBSection` + `OpenCV` / `NumPy` 渲染逐像素抗锯齿透明精灵，无白边、无方框，内置呼吸光晕与星芒高光。
  - **四态表情联动 + 3x 超采样抗模糊**：睡眠按压/长按切换为闭眼不耐烦表情，松手弹出哈气；哈气按压/长按切换为闭嘴委屈表情，松手回到睡眠。压缩与 `1.0s` 阻尼弹簧动画全程直接从 `3x` 高清母版下采样（`INTER_AREA`），保持约 `240+ FPS` 渲染速度与锐利线条，同时带微抖动防误触分离（位移 `<= 6px` 判定为点击，`> 6px` 判定为拖拽）。
- **窗口左右贴边自动吸附 & 哄睡半藏探头**
  - 拖拽至 Antigravity 主窗口左/右可见边缘 `44px` 内松手，自动吸附到对应边缘并按 Windows 11 `DWMWA_EXTENDED_FRAME_BOUNDS` 严格对齐可见边框。
  - **吸附态哄睡**：自动向右隐藏下半身与尾巴（贴左边时自动水平镜像），仅露出睡颜与猫耳探头；往窗内拖拽可跟手 1:1 丝滑拉出全身而不误触唤醒。
  - **吸附态点击**：平滑滑出并切换为炸毛哈气全身姿态，同时立即弹出信息监视窗口。
- **零延迟窗口绑定与智能 Z-Order**
  - 使用 `SetWinEventHook` + `BeginDeferWindowPos` / `EndDeferWindowPos` 原子化跟随 Antigravity 拖动、缩放与最小化；开启 `--watch` 后仅在 `Antigravity.exe` 存在且未最小化时自动出现。
  - 非强制最前（non-topmost）精准插槽置于 Antigravity 窗口正上方：切到游戏或浏览器时不会遮挡其他应用，最小化其他窗口时挂件仍留在 Antigravity 页面上即时恢复。
- **实时上下文与 Token 遥测面板**
  - 自动读取 `~/.gemini/antigravity/annotations/*.pbtxt` 实时追踪当前正在查看的对话窗口，每 `100ms` 增量读取对应 `transcript.jsonl`。
  - **当前窗口上下文**：实时占用 Token、占比进度条，支持 `128K` / `200K` / `512K` / `1M` / `2M` / 自定义上限预设。
  - **本窗口累计 Token**：累计总量与 `新输入 · 缓存 · 输出 · 步数` 拆分。
  - **可视化缓存命中率**：同时展示整窗累计与末步实时命中率，配合双色分段条直观呈现缓存复用比例。
  - **实时消耗速度**：基于 `30s` 滚动时间窗实时计算总速率与输出生成速率（`tok/s`），空闲后自动衰减归零。
- **守护进程自恢复 & 开机自启动**
  - 支持 `--supervisor` 守护模式，挂件意外退出自动拉起；通过 `install_autostart.py` 一键安装静默 Startup `.vbs` 自启动。

---

## 📦 快速开始 / Quick Start

### 环境要求
- Windows 10 / 11
- Python 3.11+（需包含标准库 `tkinter`）

### 安装与运行

```bash
git clone https://github.com/132DD/antigravity-context-pet.git
cd antigravity-context-pet
pip install -r requirements.txt
```

直接双击或在终端运行启动脚本（后台静默 `--supervisor` + `--watch` 模式）：

```bat
start_widget.bat
```

或手动命令行启动：

```bash
# 守护 + 自动监听 Antigravity 进程
python app.py --supervisor

# 仅启动单实例监听（不经过守护进程）
python app.py --watch

# 独立测试显示（无需 Antigravity 进程）
python app.py
```

### 设置开机自启动（可选）

```bash
# 安装 Windows Startup 静默自启动 (.vbs)
python install_autostart.py

# 卸载开机自启动
python install_autostart.py --uninstall
```

---

## 🖱️ 交互与右键菜单

- **左键点击小人**：切换 `哄睡 ↔ 唤醒哈气`，同步立刻收起 / 展开监控面板。
- **按住拖拽小人 / 监控栏顶部**：移动位置；靠近 Antigravity 左右边缘松手自动吸附半藏，从边缘向内拖拽即可拉出全身。
- **右键点击小人**：
  - 打开 / 收起监视窗口
  - 锁定位置（防误拖）
  - 调整立绘大小（`小号 160px` / `标准 236px` / `大号 280px · 默认` / `超大号 320px`）
  - 重新生成并加载立绘
  - 暂时隐藏（下次打开反重力恢复）
  - 完全退出挂件（同时正常结束守护进程）

---

## 🎨 自定义立绘 / Custom Sprites

将白底或透明背景角色图放在 `assets/` 目录中：
- `assets/custom_idle.png`（或 `.jpg`）
- `assets/custom_idle_press.png`（可选，睡姿按压表情）
- `assets/custom_hiss.png`（或 `.jpg`）
- `assets/custom_hiss_press.png`（可选，哈气按压表情）

然后运行 `python prepare_assets.py`，或在挂件右键菜单点击 **「重新生成并加载立绘」**，即可自动去白底、消除杂边并生成透明 `1x` 与 `3x` HD 立绘文件。

---

## 📁 目录结构 / Project Structure

```text
antigravity-context-pet/
├── app.py                  # 主控制器、Win32 事件钩子跟随与 --supervisor 守护模式
├── pet_window.py           # 逐像素透明 Win32 桌宠渲染、弹簧动画、按压切脸与贴边吸附
├── monitor_panel.py        # 深色玻璃质感上下文与速率监视面板
├── context_reader.py       # Antigravity 本地日志 (.pbtxt / transcript.jsonl) 解析与缓存
├── prepare_assets.py       # 自动抠图与 1x / 3x HD 透明立绘预处理工具
├── install_autostart.py    # Windows Startup 静默自启动安装/卸载脚本
├── start_widget.bat        # 便携启动批处理脚本
├── requirements.txt        # Python 依赖列表
├── LICENSE                 # MIT License
└── assets/
    ├── idle.png / *_hd.png       # 睡姿透明立绘 (1x & 3x HD)
    ├── idle_press.png / *_hd.png # 睡眠按压不耐烦立绘 (1x & 3x HD)
    ├── hiss.png / *_hd.png       # 哈气透明立绘 (1x & 3x HD)
    ├── hiss_press.png / *_hd.png # 哈气按压委屈立绘 (1x & 3x HD)
    └── raw/                      # 原始立绘原图 (idle/hiss 及按压态原图)
```

---

## 📄 License

[MIT](LICENSE)
