# Foldertime

**任意文件夹的免费本地「时间机器」。**

一条命令给文件夹拍快照，在浏览器里浏览它的完整历史、看清每一次改动，然后一键恢复某个文件——或整个文件夹。
不需要 Git，不需要云，不需要账号，不需要订阅，**零第三方依赖**。

[![License: MIT](https://img.shields.io/badge/license-MIT-dd5a2e)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-1c1b18)
![Dependencies: 0](https://img.shields.io/badge/dependencies-0-2f7d4f)
![Platforms: Linux · macOS · Windows](https://img.shields.io/badge/platform-Linux%20%C2%B7%20macOS%20%C2%B7%20Windows-54514b)

[English README](README.md)

![Foldertime —— 快照时间线与文件列表](docs/images/timeline.png)

```bash
foldertime init          # 开始跟踪一个文件夹
foldertime snap -m "重构之前"
foldertime ui            # 在浏览器里打开本地时间线
```

---

## 为什么还要再造一个备份工具？

上周改坏了一个文件，今天想要它之前的版本；或者误删了一份草稿，现在又需要它。没有版本历史，这些东西就真的没了。

但现有的方案都差点意思：

- **macOS 时间机器（Time Machine）** 面向整台 Mac 和外置硬盘——防灾难很好用，但只想要某个文件夹昨天的版本时并不顺手，而且只有 macOS 有。
- **Windows 文件历史记录** 覆盖整个用户库，要额外硬盘、要手动开启，单个文件出问题时很少有人会想到它。
- **Dropbox / OneDrive 的版本历史** 很方便——但只在付费的云同步文件夹里、在别人的服务器上、只保留套餐允许的时间。
- **Git** 很好，如果你本来就在用它。但 `init`、暂存、提交、`.gitignore`、合并冲突——对一个笔记文件夹、一份设计导出或一堆数据来说仪式感太重，而且它对二进制文件并不友好。
- **restic / borg / Timeshift / rsync-time-backup** 是严肃的备份引擎，面向整机或全盘备份，需要先配置好仓库和目标盘；它们不会给「某个文件夹的历史」提供可以点来点去的界面。

Foldertime 走的是另一条路：**一个文件夹，零配置，浏览器里的可视化时间线**。

- 选*任意*文件夹：写作项目、Obsidian 笔记库、调研资料、交付给客户的成果、Lightroom 导出、配置目录、毕业论文、随手写脚本的小目录……
- `foldertime snap` 一条命令搞定，或者交给 `foldertime watch` 自动拍。
- `foldertime ui` 打开一个纯本地、离线的页面：所有快照排在时间线上，可以预览文件、看任意版本的彩色 diff、对比任意两个时间点、一键恢复。
- 所有数据都放在文件夹旁的隐藏目录 `.foldertime/` 里，永不离开你的电脑。
- **零第三方依赖**：只用 Python 3.9+ 标准库。Linux、macOS、Windows 都能跑。

---

## 适合人群

- **写作者、学生与科研人员**：论文、稿件、读书笔记、调研资料 —— 改坏了随时翻回上一版，不用再靠「终稿_v3_真的最终版」。
- **设计师、剪辑师、摄影师**：PSD、工程文件、Lightroom 导出这类大文件的迭代版本，每次都存一份太占地方；Foldertime 按内容去重，只多存改动的部分。
- **经常改方案、改表格的职场人**：PPT、Excel、合同、报价单一律自动留档，客户说「还是用上一版吧」时一键找回，不用重做。
- **开发者与运维**：重构前、改配置前 `foldertime snap` 一下，出问题一键还原；不想为二进制文件和大目录折腾 Git 的话尤其合适。
- **注重隐私、或在内网 / 离线环境工作的人**：数据只存在本地 `.foldertime/`，不联网、不要账号、零第三方依赖。
- **不想敲命令行的人**：`foldertime ui` 打开浏览器时间线，看快照、看 diff、点一下恢复，全程可视化。

**不适合**：整机 / 全盘灾难恢复（请用时间机器、restic、borg）、跨设备同步、多人协作 —— Foldertime 只关心「一个文件夹的历史」。

---

## 快速开始

Foldertime 还没有发布到 PyPI（v0.1.0），先从源码安装：

```bash
git clone <本仓库地址> foldertime
cd foldertime
pipx install .            # 或者：pip install .
```

然后，进入任何你在意的文件夹：

```bash
cd ~/my-important-folder
foldertime init
foldertime snap -m "first snapshot"
# 改几个文件……
foldertime snap -m "rewrite the intro"
foldertime ui             # 打开 http://127.0.0.1:8765/
```

想先随便看看？生成截图里用到的示例项目：

```bash
foldertime demo ~/product-launch
foldertime ui -C ~/product-launch
```

或者不安装，直接从仓库运行：

```bash
# 在仓库根目录，配合 PYTHONPATH=src
PYTHONPATH=src python3 -m foldertime demo /tmp/demo
PYTHONPATH=src python3 -m foldertime ui -C /tmp/demo
```

---

## 五分钟上手（命令行）

```console
$ foldertime log -C ~/product-launch
Snapshots in /home/me/product-launch  (5 total, newest first)

20261225-231048-a156  2026-12-25 23:10  +2 ~2 -0      [manual]    Add landing page draft and update waitlist
20261225-185048-736d  2026-12-25 18:50  +0 ~1 -0      [manual]    Fix typos in proposal
20261223-222048-0090  2026-12-23 22:20  +1 ~2 -1      [manual]    Update budget after vendor quotes
20261223-015048-6814  2026-12-23 01:50  +1 ~1 -0      [manual]    Draft launch plan and checklist
20261222-005048-0ca7  2026-12-22 00:50  +7 ~0 -0      [initial]   Initial import

$ foldertime status -C ~/product-launch
Folder         /home/me/product-launch
Last snapshot 20261225-231048-a156  2026-12-25 23:10 (40 min ago)
               "Add landing page draft and update waitlist"
Tracked       10 files, 4.28 KB

Changes since last snapshot  (3)
  modified   budget.csv
  added      notes/todo.md
  deleted    src/app.py

$ foldertime diff -C ~/product-launch --name-only
M  budget.csv
A  notes/todo.md
D  src/app.py

$ foldertime diff -C ~/product-launch --file budget.csv
Diff: 20261225-231048-a156 -> working folder

modified  budget.csv  (+1 -0)
--- a/budget.csv
+++ b/budget.csv
@@ -5,3 +5,4 @@
 Photography,Ana,1200,950,Studio day March 2
 Packaging,Ana,2400,0,Recycled cardboard
 Certification consulting,Jon,2400,0,EU and UK
+Launch event,Jon,2500,0,Not approved yet
```

恢复同样直接：

```bash
foldertime restore latest --file budget.csv            # 撤销单个文件的修改
foldertime restore 20261223-222048-0090                # 把整个文件夹恢复到那一刻
foldertime restore 20261223-222048-0090 --dry-run      # 先看看会发生什么
```

快照可以用完整 id、唯一前缀或 `latest` 来引用。**在改动任何文件之前**，只要当前文件夹和最新快照不一样，
Foldertime 会先保存一个 `pre-restore` 安全快照——所以**每一次恢复本身都可以再被恢复回去**。

---

## 时间线界面

`foldertime ui` 会启动一个只监听 `127.0.0.1` 的小型本地 Web 服务，并打开一个内嵌在包里的单页应用——没有 CDN、
没有外部字体、不发任何网络请求，断网也能用。

**所有快照，一条时间线。** 左侧栏按天分组显示快照；主区域列出所选快照的文件，并用 `A`（新增）/ `M`（修改）/
`D`（删除）标记它相对上一个快照的变化，下方还有「REMOVED IN THIS SNAPSHOT」分组。`Restore this folder` 可以把
整个文件夹恢复到那一刻。

**预览与单文件历史。** 点击任意文件会从右侧滑出抽屉：带行号的文本预览（图片直接显示，二进制文件给出提示），
以及「Changes vs previous」标签里的彩色 diff。你可以在抽屉里下载这个版本，或只恢复这一个文件。

![文件抽屉：budget.csv 的彩色 diff](docs/images/file-changes.png)

**对比任意两个时间点。** 选任意两个快照——或「某个快照 vs 当前工作文件夹（Working folder）」——交换方向，
查看发生变化的文件列表，点文件即可看具体 diff。

![对比两个快照](docs/images/compare.png)

**未保存的改动一目了然。** 「Unsaved changes」标签显示工作文件夹相对最新快照改了什么，满意就点
「Snap these changes」一键保存。

![未保存改动标签页](docs/images/changes.png)

其他细节：

- 按 `Esc` 关闭抽屉或弹窗。
- 快照 id 可一键复制，方便在终端里 `foldertime restore <id>`。
- 恢复前会弹窗确认，并提醒：在该快照之后新增的文件会被移除（被忽略的文件永远不会被动）。
- 所有内容在渲染前都会做 HTML 转义。

---

## 命令一览

| 命令 | 作用 |
| --- | --- |
| `foldertime init [path]` | 开始跟踪一个文件夹（创建 `.foldertime/`）。`--max-file-size MB` 设置单文件上限（默认 50）。 |
| `foldertime snap [-m MSG]` | 保存快照。`--allow-empty` 无变化也记录；`--rehash` 重新读取所有文件，不信任「大小 + mtime」判断。 |
| `foldertime log [-n N] [--json]` | 列出快照，最新的在前（`-n 0` 显示全部）。 |
| `foldertime status [--json]` | 显示工作文件夹相对最新快照的变化。 |
| `foldertime diff [--from A] [--to B] [--file P] [--name-only] [--no-color]` | 对比快照 / 工作文件夹。只给 `--to <快照>` 时，自动和它前一个快照比较。 |
| `foldertime restore <snapshot> [--file P] [--dry-run]` | 恢复一个文件或整个文件夹。`<snapshot>` 可以是 id、唯一前缀或 `latest`。 |
| `foldertime watch [--interval S] [--quiet S] [--min-gap S] [--once]` | 检测到变化时自动拍快照（默认：每 15 秒检查、3 秒静默期、两次自动快照至少间隔 60 秒）。`--once` 只检查一次就退出。 |
| `foldertime ui [--port N] [--no-open]` | 打开本地时间线界面（默认从 8765 起找第一个空闲端口）。 |
| `foldertime gc [--keep-last N] [--keep-days D] [--dry-run]` | 清理旧快照和无用对象（默认：保留最新 50 个 + 最近 30 天每天一个）。 |
| `foldertime info [--json]` | 仓库统计：快照数、跟踪文件数、逻辑大小 vs 去重后实际大小。 |
| `foldertime demo [path]` | 生成一个带真实历史的示例项目（默认 `./foldertime-demo`）。 |

除 `init` 和 `demo` 外，所有命令都支持 `-C DIR` / `--dir DIR` 指定文件夹。退出码：`0` 成功、`1` 出错、`130` 被中断。

### 自动快照

`foldertime watch` 就是「设好不用管」模式：

```bash
foldertime watch -C ~/notes
# Watching /home/me/notes
#   check every 15s · quiet period 3s · minimum gap 60s
# Snapshots are saved automatically when files change. Press Ctrl+C to stop.
# [09:41:07] snapshot 20261225-094107-3fa1 saved  ~2  (1.2 KB)
```

启动时若已有未保存的改动会立刻拍一张；之后轮询文件夹，等写入停下来后记录一张 `auto snapshot`，两次之间至少间隔
`--min-gap` 秒。交给系统的服务管理器就能开机自启：

**Linux（systemd 用户服务）** —— 保存为 `~/.config/systemd/user/foldertime-watch.service`：

```ini
[Unit]
Description=Foldertime automatic snapshots

[Service]
ExecStart=%h/.local/bin/foldertime watch -C %h/notes
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user enable --now foldertime-watch
```

**cron（Linux / macOS）**——macOS 也可以用 `launchd`，Windows 用「任务计划程序」或下面这条命令：

```cron
*/10 * * * * /home/me/.local/bin/foldertime watch -C /home/me/notes --once
```

```powershell
schtasks /Create /SC MINUTE /MO 10 /TN "Foldertime notes" /TR "foldertime watch -C C:\Users\me\notes --once"
```

---

## 保存什么，不保存什么

被跟踪的文件夹里会有一个隐藏目录 `.foldertime/`：

- `objects/` —— 文件内容，以 SHA-256 寻址，用 zlib 压缩。**相同内容只存一份**，跨文件、跨快照去重：没变的文件不会
  被重复复制，重命名不占额外空间；改了三个文件再拍一张快照，基本只新增这三个文件的大小。
- `index.db` —— SQLite 索引：快照、路径、大小、mtime、哈希。
- `config.json`、`lock` —— 配置与写锁（防止两个写入者同时操作）。

几条重要规则：

- **默认忽略**：`.git`、`node_modules`、`__pycache__`、`.venv`、`venv`、`.mypy_cache`、`.pytest_cache`、
  `.ruff_cache`、`.DS_Store`、`Thumbs.db`、`*.pyc` 以及 `.foldertime` 本身——这样「随手给文件夹拍快照」才真的可行，
  不用为随时能重装的依赖付费。
- **`.foldertimeignore`** —— 可选，每行一个模式：`*`、`?` 通配符；结尾 `/` 只匹配目录；行首 `!` 表示重新包含；
  含 `/` 的模式从文件夹根开始匹配（和 `.gitignore` 的直觉一致）。这个忽略文件本身也会像普通文件一样被跟踪。
- **不跟踪**：空目录、符号链接和其他特殊文件、超过大小上限的文件（默认 50 MB，可在 `foldertime init --max-file-size`
  设置）。快照会告诉你跳过了几个超大文件。
- **恢复的保真度**：恢复内容、POSIX 权限位和修改时间；恢复整个文件夹时会删除快照之后新增的文件、找回已删文件、
  清理变空的目录，并且**永远不碰被忽略的文件**。Windows 上不保留 POSIX 权限位。
- **清理**：`foldertime gc --dry-run` 先告诉你将会释放什么；实际执行时保留最新 `--keep-last` 个快照 + 最近
  `--keep-days` 天里每天最后一个快照，再删掉其余快照和没有任何快照引用的对象。

---

## 安全与隐私

- **100% 本地**：没有遥测、没有账号、不发起网络请求；界面不加载任何外部资源。
- **只监听回环地址**：Web 服务只绑定 `127.0.0.1`。修改状态的请求（`POST`）必须带 `X-Foldertime: 1` 请求头，
  如果带有 `Origin` 还必须同源——浏览器里随便打开的网站无法触发快照或恢复。
- **不会越出文件夹**：来自 API 的路径都会规范化和校验，任何试图跳出被跟踪文件夹的路径都会被拒绝。
- **可撤销的恢复**：只要当前文件夹和最新快照不同，恢复前都会写一个 `pre-restore` 快照。
- **静态存储不加密**：`.foldertime/` 里的内容是压缩的，但**没有加密**。请像保护文件夹本身一样保护它；建议开启
  全盘加密。加密存储已在路线图上。
- **它本身不是备份**：历史记录在同一个磁盘上。磁盘坏了，历史也没了——重要数据请把文件夹（或 `.foldertime/`）
  复制到另一块盘或云端。
- **不要把 `.foldertime/` 提交进 Git**：`foldertime init` 检测到 `.git` 时会提醒你把它加进 `.gitignore`。

---

## 和同类工具对比

| | 时间机器 | Windows 文件历史 | Dropbox / OneDrive 历史 | Git | restic / borg / Timeshift | **Foldertime** |
| --- | --- | --- | --- | --- | --- | --- |
| 范围 | 整台 Mac | 用户库 | 云同步文件夹 | 仓库内的文件夹 | 整机 / 全盘 | **任意单个文件夹** |
| 上手成本 | 外置硬盘 | 额外硬盘 + 设置 | 云账号 | `init` + 提交 + `.gitignore` | 配置仓库 + 目标 | **`init`、`snap`** |
| 费用 | 随 Mac 免费 | 随系统 | 绑定套餐 | 免费 | 免费 | **免费（MIT）** |
| 可视化时间线 | ✅ | 部分 | ✅（网页） | ✖（或 IDE 插件） | ✖ | **✅ 本地网页** |
| 一键恢复 | ✅ | ✅ | ✅ | ✖ | ✖ | **✅ 文件或整个文件夹** |
| 对二进制文件友好 | ✅ | ✅ | ✅ | 勉强 | ✅ | **✅** |
| 去重存储 | ✅ | ✖ | — | ✅ | ✅ | **✅** |
| 平台 | macOS | Windows | 全平台 | 全平台 | 主要 Linux | **Linux · macOS · Windows** |
| 运行时依赖 | — | — | — | git | 原生二进制 | **仅 Python 标准库** |

时间机器、文件历史和云版本回滚在各自擅长的场景（保护整机、保护云同步文件夹）都很好；Foldertime 面向的是你此刻
正在用的那个文件夹，零仪式感。如果文件夹本身是个 Git 仓库，可以把 Foldertime 当作补充：Git 记录你提交的文本历史，
Foldertime 记录整个文件夹「当时实际的样子」——包括二进制文件、未跟踪的文件和被 Git 忽略的东西。

---

## 常见问题

**Foldertime 算备份吗？**
它是在同一块盘上的版本历史——适合「糟糕，撤回一下」，不适合「笔记本被偷了」。真正的备份请把 `.foldertime/`
（或文件夹）复制到别处。

**会占多少磁盘空间？**
只存唯一的内容，并且压缩。改动很少的快照几乎不占空间。`foldertime info` 可以看到逻辑大小、去重后大小和磁盘占用；
`foldertime gc` 可以裁剪历史；大小上限则把超大文件挡在外面。

**恢复错快照了怎么办？**
恢复前会生成 `pre-restore` 快照（当文件夹与最新快照不同时）。在时间线里选中它再恢复一次即可。

**重命名文件会怎样？**
在那个快照里表现为一个文件被删除、一个文件被新增（Foldertime 不做重命名检测），但因为内容去重，文件内容不会存两份。

**会跟踪目录权限、空目录或符号链接吗？**
不会。只跟踪普通文件的内容、POSIX 权限位和 mtime。

**能用在网络盘、WSL 或云同步文件夹上吗？**
本质是普通文件读写加 SQLite，通常能用；但网络共享上的文件锁和 mtime 不可靠——不要一边被同步客户端反复改写、
一边对它开 `watch`。

**一个文件夹一个 `.foldertime`？**
是的，没有跨文件夹的全局索引。

**怎么停止跟踪？**
删掉文件夹里的 `.foldertime/` 即可，其他东西不会被碰。

**为什么用 Python？**
每个系统都自带或者一条命令就能装，而「零依赖」意味着五年后它依然跑得起来。整个项目很小：核心引擎、CLI、HTTP 服务
和一个内嵌的 HTML 页面。

---

## 路线图

- `.foldertime/` 的可选静态加密（口令派生密钥）。
- 原生文件系统监听（inotify / FSEvents / ReadDirectoryChangesW）替代轮询。
- 固定（pin）快照，`gc` 永不删除。
- 在界面里跨快照搜索文件内容。
- 更完整的 `.foldertimeignore` 兼容性、可修改大小限制的配置命令。
- 界面多语言（English / 简体中文）。

欢迎提 issue 和想法——见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 开发

项目没有运行时依赖，测试也只用标准库的 `unittest`。

```bash
git clone <本仓库地址> foldertime
cd foldertime

# 83 个测试：存储引擎、忽略规则、恢复、gc、CLI、HTTP API
python3 -m unittest discover -s tests -v

# 不安装直接玩 CLI
PYTHONPATH=src python3 -m foldertime demo /tmp/demo
PYTHONPATH=src python3 -m foldertime ui -C /tmp/demo --no-open

# 重新生成 docs/images 里的截图（需要 Playwright + Chromium）
python3 scripts/screenshots.py
```

目录结构：

```
foldertime/
├── pyproject.toml              # 打包元数据（setuptools，零依赖）
├── src/foldertime/
│   ├── core.py                 # 仓库、内容寻址存储、快照、diff、恢复、gc
│   ├── cli.py                  # argparse 命令行
│   ├── web.py                  # 本地 HTTP API（标准库 http.server）
│   ├── ui.html                 # 单文件时间线界面（无外部资源）
│   ├── demo.py                 # 示例项目生成器
│   └── util.py                 # 格式化小工具
├── tests/                      # testlib.py、test_core.py、test_cli.py、test_web.py
├── scripts/screenshots.py      # 重新生成 docs/images（开发工具，需要 Playwright）
└── .github/workflows/ci.yml    # Linux / macOS / Windows × Python 3.9–3.13 的测试
```

---

## 许可

[MIT](LICENSE) © Foldertime contributors