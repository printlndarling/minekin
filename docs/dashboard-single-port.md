# 本地单端口后台

后台构建后可直接由 Gateway 提供，不再需要长期运行 Vite 或第二个代理端口。此入口用于源码部署；尚不是包含客户端、Java 和后台资产的一键发行包。

在项目根目录安装既有依赖并构建（已有依赖可跳过安装）：

```powershell
uv sync --frozen
pnpm --dir dashboard install --frozen-lockfile
pnpm --dir dashboard build
uv run --frozen python -m gateway.server --data-root C:/你的Minekin数据目录 --kin 你的Kin标识 --dashboard-dir dashboard/dist
```

打开 `http://127.0.0.1:8787/`。根页面会转到 `/?adapter=gateway&gateway=.`，使用同源真实 API，不切到模拟数据。数据根须是已经初始化的 Minekin 根；`--kin` 是数据中的 Kin 标识，不是服务器上的玩家名称。保留既有身份和数据，不为开页面重新初始化、删除或迁移。需要已有受控 Docker 运行环境时，在相同环境中运行 Gateway，不能把宿主页面可访问当作游戏客户端可启动。

省略 `--dashboard-dir` 保持原 API-only 行为；Vite 开发方式仍可使用。Ctrl-C 关闭本 Gateway；受管会话收尾沿用已有生命周期逻辑，并非删除数据。浏览器支持状态以实际读数为准：没有媒体采集仍无 Live View，尚无技能步时没有模型成本数据。

只提供显式构建目录的 `index.html` 和有限类型的顶层 `assets/` 文件。启动时读取有限字节快照，缺失依赖/符号链接/超出预算即失败。无目录列表、仓库文件、运行数据、密钥文件、source map 或 SPA 任意路径回退；重建页面后重启 Gateway 才更新资产。不要把不可信构建目录传入此参数。默认监听 loopback，不启用公网/CORS，不增加模型调用或游戏输入权限。

验证覆盖真实 HTTP 的 HTML/JS 与 API 同源读取、旧路由、写方法拒绝、路径穿越及构建缺失；游戏和真实模型仍须另外验收。

## 可复跑的真实浏览器验收

```powershell
pnpm --dir dashboard build
pnpm --dir dashboard exec playwright test --config playwright.single-port.config.ts
```

该独立套件自己启动 loopback Gateway 和临时 SQLite 身份，不启动 Vite、不替换 fetch，也不接入用户数据根。Chromium 验证根页面转向真实 API、目标保存与刷新读回、停机显式改名与 SQLite revision、跨源写拒绝和私有文件拒绝；不点击启动/探测/模型测试。需要已安装 Playwright Chromium；端口占用时设置 `E2E_SINGLE_PORT`，不会复用未知服务。

验收夹具独有的带随机令牌退出请求会先关闭数据库再清理它自己创建的临时根；该测试控制路由不存在于产品 Gateway。异常硬杀仍可能留下系统临时目录，不能自动扫描删除其他会话数据。2026-10-04 本机 Chromium 两用例通过（真实界面和真实本地 API，未包含游戏/JVM/模型供应商）。

启动任务卡分别显示准备、监督、收尾、失败与监督中断。准备进度按处理文件条数计（含缓存核对），不是下载字节或入服百分比；准备返回后的新取得/缓存复用计数也不证明游戏可操作。准备中取消或失败时，不把中间计数当作完整缓存清单；输入释放沿用独立读数，不从任务结束推断。新增窄屏 Chromium 用例仅替换任务查询以覆盖准备→监督两种界面状态，另外两用例仍走真实 Gateway/SQLite；三用例均不是游戏或真实下载验收。

## 看正在玩的 Minecraft 画面

带采集的 demo 会话会把游戏窗口的画面送到面板首页。默认开启，不需要另开参数：

```bash
MINEKIN_SERVER_JAR=.tmp/mc-1.20.1-server.jar \
MINEKIN_DEMO_VOLUME=minekin-local-demo2 \
MINEKIN_DEMO_KIN=kin-3x3-fresh-20261002 \
MINEKIN_DEMO_BUNDLE_PROFILE=/src/tests/fixtures/runtime-input/bundle-candidate-1.20.1.json \
bash test-orchestrator/runner/demo.sh --skills
```

面板另开一个终端：

```bash
MINEKIN_DEMO_VOLUME=minekin-local-demo2 \
MINEKIN_DEMO_KIN=kin-3x3-fresh-20261002 \
bash test-orchestrator/runner/demo.sh --browse
```

打开 `http://127.0.0.1:5175/?adapter=gateway&gateway=/gateway`。会话开始后，首页出现带「实时」标记的游戏画面；会话结束后画面断开，页面写明断开，不保留最后一帧。

- 画面来自 Xvfb 上的游戏窗口。`domain.sh` 用 ffmpeg 抓帧，`tools/live_view_stream.py` 把 JPEG 发成 MJPEG，容器内监听 `0.0.0.0:8790`，`run.sh` 只把它发布到 127.0.0.1 的同一端口。
- 面板开发服务器把 `/live/status` 和 `/live/stream.mjpg` 转到 `MINEKIN_LIVE_TARGET`（默认 `http://127.0.0.1:8790`）。读模型端口和画面端口是两个端口，`run.sh` 拒绝它们取同一个值。
- 关闭采集用 `MINEKIN_DEMO_LIVE_VIEW=0`，换端口用 `MINEKIN_DEMO_LIVE_PORT`。面板一侧要跟着改 `MINEKIN_PANEL_LIVE_TARGET`。
- 没有登录校验，也不对外发布；它只用于本机演示。别把这个端口映射到公网。
- 从面板「开始玩」触发的会话不经过 `domain.sh`，没有采集进程；首页会说明没有画面，不会放示例视频或旧截图。

2026-12-07 本机核对：`/live/status` 返回 `{"streaming": true, "frames": 45, "last_frame_age_ms": 34, "error": null}`，Chrome 首页显示真实的 Minecraft 日落画面和「实时」标记。没有验证其它浏览器、远程网络、多观众、长时间断流和声音。
