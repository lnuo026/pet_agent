# ADR 0002：用 uv 做依赖声明与锁定

- 状态：已接受
- 日期：2026-12-07
- 相关：`pyproject.toml`、`uv.lock`、`README.md`、`笔记/统一生产级学习开发计划.md` 阶段 0

## 背景

在此之前，本项目**没有任何依赖记录**。既没有 `requirements.txt`，也没有 `pyproject.toml`。`.venv` 是几个月里逐次 `pip install` 攒出来的，而 `.venv` 本身被 `.gitignore` 排除。结果是：克隆这个仓库的人只拿到源码，装什么版本全靠猜。

清点时发现的事实：

1. **7 个直接依赖，对应 48 个实际安装的包。** 代码真正运行在那 48 个包的总和上，而不是那 7 个。中间 41 个是被传递拖进来的，从来没有被任何文档记录过。

2. **两处「蹭用他人依赖」。** `app/tests/test_api_baseline.py` 使用 `fastapi.testclient.TestClient`，它底层需要 `httpx`；但 `httpx` 在环境中的来源是 `Required-by: google-genai`。同样，`manual_probe.py` 的 `from dotenv import load_dotenv` 依靠的 `python-dotenv` 来源是 `Required-by: pydantic-settings`。两处都只是碰巧能用。一旦上游库更换内部实现，项目会在一行未改的情况下崩溃，且排查方向会严重误导——第一反应必然是去查自己改了什么。

3. **阶段 0 的任务是建立性能基准。** 基准的意义在于可比较：今天测出的数字要和阶段 9 优化后的数字对比。若期间依赖版本自由漂移，差值里就混入了未受控变量，基准失去意义。因此消除依赖版本这个变量，必须排在基准测试之前。

## 决策

采用 **uv** 作为依赖管理工具，通过 Homebrew 安装在虚拟环境之外。

采用两个文件、职责分离：

- `pyproject.toml` —— **声明意图**。手写，只列直接依赖，版本写宽松下限（如 `fastapi>=0.139`）。运行时依赖放 `[project] dependencies`，测试工具放 `[dependency-groups] dev`。
- `uv.lock` —— **记录结果**。由 `uv lock` 生成，1028 行，含全部 48 个包的精确版本与哈希值。永不手改。

两个文件都纳入版本控制；`.venv` 继续排除。

同时在 `pyproject.toml` 中加入 `[tool.pytest.ini_options]`，声明 `pythonpath = ["."]` 与 `testpaths = ["app/tests"]`。

## 理由

**为什么必须是两个文件而不是一个。** 依赖解析是一个约束满足问题：每个包各自声明对其他包的版本区间要求，解析器要在全部不等式的交集中为 48 个包各选一个具体版本。这个求解的输入（意图）与输出（结果）性质完全不同——输入是人的判断，输出会随时间漂移（上游发新版就可能解出不同答案）。混在一个文件里，半年后看到 `anyio==4.13.0` 将无法判断它是自己要的还是被拖进来的，于是既不敢删也不敢升。

**对比 pip + `requirements.txt`。** pip 只负责安装，不负责锁定。`pip freeze` 导出的是一份拍平的清单，恰好丢失了「直接 / 间接」这一关键信息，正是上面说的那种无法维护的状态。本项目两处依赖蹭用，就是在这种模式下长期未被发现的。

**对比 poetry 与 pdm。** 两者都能正确区分声明与锁定，成熟度高于 uv。否决的理由是速度与报错质量：uv 用 Rust 实现，并行下载并带全局缓存，解析和安装比 pip / poetry 快一到两个数量级；其 PubGrub 解析器在无解时输出可读的约束链。本次写错版本号时的真实输出为：

```
Because only fastapi<=0.165.2 is available and your project depends on
fastapi>=0.319, we can conclude that your project's requirements are
unsatisfiable.
```

错误在求解阶段即暴露，没有发生任何安装动作。这与「装到一半失败、环境处于半残状态」是本质区别。

**生态现状。** uv 2024 年发布，至 2026 年已成为 Python 新项目的主流选择。本项目用于作品集展示，采用当前主流工具比采用五年前的主流工具更具说明力。

**为什么运行时与开发依赖要分组。** 当前它只是一个声明上的区分，尚未被利用；设立它是为阶段 17 的 Docker 镜像做准备——生产镜像将用 `uv sync --no-dev` 构建，不应包含 pytest 与 httpx。镜像更小、构建更快、攻击面更小。

**`pythonpath` 与 `testpaths` 两行配置的必要性。** 此前测试只有在 `python -m pytest` 下才能通过，因为该写法会把当前目录加入 `sys.path`；裸跑 `pytest` 会 `ModuleNotFoundError: app`。而 CI 执行的正是裸跑。另外，原 `test_triage.py` 的文件名命中 pytest 默认收集规则 `test_*.py`，其模块顶层会在 import 时真实调用 Gemini API——任何一次裸跑 `pytest` 都会消耗配额，并在网络不通时使整个测试套件在收集阶段失败。该文件已重命名为 `manual_probe.py`，`testpaths` 作为第二层防护。

## 后果

**正面：** 环境可复现。删除 `.venv` 后仅凭 `uv.lock` 即可完整重建，本次已实际验证（销毁重建后 `2 passed`）。两处依赖蹭用已被显式声明修复。锁文件带哈希校验，上游包被掉包时会拒绝安装。

**负面——他人多一步门槛。** 协作者或面试官克隆仓库后，必须先安装 uv 才能运行。相比 `pip install -r requirements.txt` 这个几乎人人都会的命令，这是一道额外的台阶。README 已把安装 uv 列为第 1 步以降低摩擦。

**负面——工具年轻。** uv 比 poetry 年轻得多，冷门包可能存在边角兼容问题。本项目 7 个直接依赖均为主流库，当前风险很低，但这是一个随依赖增加而上升的风险。

**负面——锁文件格式专有。** `uv.lock` 是 uv 自有格式，不是跨工具标准。将来若迁移到其他工具，锁文件需要重新生成，届时解析出的版本组合可能与现在不同。

**已知局限——锁不住解释器本身。** `uv.lock` 锁定的是包，不是 Python 版本。`requires-python = ">=3.14"` 只约束下限；本机为 3.14.6，他人可能是 3.14.2。真正锁死解释器是阶段 17 Docker 镜像的职责。

**已知局限——锁文件不会自动更新。** 依赖发布安全补丁时，本仓库仍钉在旧版本。需要在阶段 16 配置 Dependabot 或定期执行 `uv lock --upgrade`，否则「可复现」会逐步变成「长期停留在有漏洞的版本上」。此项尚未执行。

## 验证方式

```bash
uv lock                 # 解析，生成 uv.lock，不安装
rm -rf .venv            # 销毁环境（先 deactivate）
uv sync                 # 仅凭锁文件重建
uv run pytest           # 预期 2 passed
```

第三步不可跳过。不删除重建，就无法确认锁文件的信息是否足以还原环境；而真正按锁文件安装的场合（换机器、CI、Docker 构建）全部是操作者不在场、出错难以排查的场合。
