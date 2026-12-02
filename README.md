# HA LinkBridge

[![Tests](https://github.com/54alin/ha-linkbridge/actions/workflows/tests.yml/badge.svg)](https://github.com/54alin/ha-linkbridge/actions/workflows/tests.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

**HA LinkBridge** 是一个独立的 Home Assistant 自定义集成，把来自
[`xiaomi_home`](https://github.com/XiaoMi/ha_xiaomi_home) 的小米米家智能开关、风扇和空调，
以“开关”形态接入华为智慧生活（HiLink）生态，实现华为智慧生活 App 与小艺语音的双向控制。

本项目从零实现，仅依赖华为 HiLink SDK 内置的 **PID 002** 与 **PID 008** 两个标准品类，
不引入产品注册表或第三方适配器框架，专注于三类设备：

| Home Assistant 域 | 来源 | 华为侧 PID | 暴露能力 |
| --- | --- | --- | --- |
| `switch` | `xiaomi_home` | **002** | 开 / 关 |
| `fan` | `xiaomi_home` | **008** | 开 / 关 |
| `climate` | `xiaomi_home` | **008** | 开 / 关 |

> 空调和风扇的温度、模式、风速、摆风等能力**不会**暴露给华为侧。
> 空调的任意非 `off` 模式在华为侧都显示为“开”；打开时会恢复上一次运行模式，
> 没有历史模式时按 `heat_cool → auto → cool → heat → dry → fan_only` 的顺序选择。

## 特性

- **精确来源识别**：同时检查实体 `platform` 与 config entry 的 domain，只接入
  `xiaomi_home` 的实体，不会误接其他来源的开关。
- **三类设备，固定 PID**：开关固定 PID 002，风扇/空调固定 PID 008；不依赖外部 JSON 配置。
- **实体白名单**：安装后默认接入全部符合条件的实体，可在“配置”中像 HomeKit Bridge
  一样勾选/取消勾选；取消勾选会同时删除华为侧虚拟设备。
- **双向状态同步**：HA 状态变化实时上报华为；华为 App/小艺下发命令后调用 HA 的
  `switch.turn_on/off`、`fan.turn_on/off`；空调使用 `climate.set_hvac_mode`
  选择明确的非 `off` 模式，避免默认 `turn_on` 无法覆盖 `auto`/`dry`/`fan_only` 模式。
- **稳定 SN**：基于实体注册表 `unique_id` 的 SHA-256 生成 16 位 SN，实体改名后
  华为侧绑定不会丢失。
- **网关生命周期**：卸载集成只把设备置为离线；删除集成才会注销华为侧设备并退出 SDK。
- **配对 PIN**：自动生成 8 位临时 PIN，提供传感器、按钮和选项菜单三种查看/刷新方式。
- **诊断实体**：网关在线状态、网关 SN、已接入设备数、配对 PIN，便于排障。
- **线程安全**：所有阻塞式 SDK 调用都在专用单线程执行器串行执行，避免阻塞 HA 事件循环。

## 工作原理

```text
华为智慧生活 App / 小艺
        │  华为云
        ▼
华为 HiLink SDK（内置 PID 002 / 008 profile）
        │  ctypes + 回调
        ▼
HA LinkBridge
  ├─ 发现：entity_registry → 过滤 xiaomi_home + switch/fan/climate
  ├─ 上行：EVENT_STATE_CHANGED → UpdateHAStatus({"on": 1/0})
  ├─ 下行：OnPyActionCB → switch/fan/climate.turn_on/off
  └─ 绑定：HilinkSyncBrgDevStatus(SN, ADD/ONLINE/OFFLINE/DELETE)
        │
        ▼
Home Assistant → Xiaomi Home → 米家设备
```

每个 HA 实体对应一个华为虚拟设备。多键米家开关通常会暴露多个 `switch` 实体，
它们会分别出现在华为侧，便于单独控制和命名。

## 环境要求

- Home Assistant **2024.12** 或更新版本
- 已安装并登录 [`XiaoMi/ha_xiaomi_home`](https://github.com/XiaoMi/ha_xiaomi_home)
- **Linux amd64 或 aarch64**（Home Assistant OS、Supervised、Debian/Ubuntu Container 均可）
- 华为智慧生活 App（用于添加网关和绑定设备）
- 华为账号可正常使用 HiLink/鸿蒙智家服务

> 内置 SDK 是 Linux glibc 共享库。Alpine/musl 镜像需要额外安装 `gcompat`；
> Windows、macOS 不支持。配置流程会在这类平台上直接给出错误提示。

### 与其他桥接项目共存

请勿同时启用其他会把 HA 暴露成华为网关的集成（例如 hwhomebridge 系列）。
华为 App 侧同时存在多个“HA 网关”会导致 PIN、SN 或设备归属混淆。
迁移时请先在旧集成中删除网关，再安装 HA LinkBridge。

## 安装

### HACS（推荐）

1. HACS → 右上角菜单 → **自定义存储库**
2. 添加 `https://github.com/54alin/ha-linkbridge`，类别选择 **集成**
3. 搜索 **HA LinkBridge** 并安装
4. 重启 Home Assistant

### 手动安装

1. 下载仓库
2. 将 `custom_components/ha_linkbridge/` 复制到 HA 配置目录的
   `custom_components/ha_linkbridge/`
3. 重启 Home Assistant

目录结构应类似：

```text
config/
└── custom_components/
    └── ha_linkbridge/
        ├── __init__.py
        ├── manifest.json
        ├── sdk/
        │   ├── amd64/libhilink_bridge.so
        │   ├── aarch64/libhilink_bridge.so
        │   └── config/
        └── ...
```

## 配置

### 1. 添加集成

设置 → 设备与服务 → 添加集成 → 搜索 **HA LinkBridge** → 提交。
集成没有必填参数，首次添加会自动开始扫描。

### 2. 在华为智慧生活中添加网关

1. 打开 **华为智慧生活** App
2. 右上角 **+** → 添加设备
3. 选择 **HA 网关**（不同 App 版本可能显示为“第三方网关”或“Home Assistant”）
4. 输入 HA 中的 8 位配对 PIN

PIN 的获取方式（任选其一）：

- 集成页面 → **配置** → **显示配对 PIN**
- 设备与服务中打开 **HA LinkBridge** 网关设备 → **配对 PIN** 传感器
- 按一下 **生成新配对 PIN** 按钮

PIN 默认有效 10 分钟，每次启动或刷新都会重新生成。

### 3. 选择要接入的实体

集成页面 → **配置** → **管理接入实体**。

- **自动发现（默认开启）**：接入所有符合条件的 `xiaomi_home` 实体，后续新增实体自动纳入
- 关闭自动发现后，可在**多选列表**中勾选多个实体；取消勾选会立即从华为侧删除对应虚拟设备
- 显式选择为空表示不接入任何设备
- 修改后集成会自动重载并重新对账；也可以随时点“重新扫描设备”

### 4. 验证

- **网关在线** 二进制传感器应为“开”
- **已接入设备数** 应等于你的选择数量
- 华为智慧生活中应出现对应开关/风扇/空调面板
- 在 HA 中开关设备，华为 App 状态应同步；反向操作也应生效

## 选项与诊断实体

| 实体 / 操作 | 类型 | 说明 |
| --- | --- | --- |
| 配对 PIN | 传感器 | 当前有效 PIN，属性含剩余秒数与网关 SN |
| 网关序列号 | 传感器 | SDK 分配的网关 SN |
| 已接入设备数 | 传感器 | 当前桥接的实体数量 |
| 网关在线 | 二进制传感器 | HiLink 网关是否在线 |
| 生成新配对 PIN | 按钮 | 立即生成新的 8 位 PIN |
| 重新扫描设备 | 按钮 | 立即按实体注册表重新对账 |

选项菜单还提供“显示配对 PIN”和“重新扫描设备”两个一步式页面。

## 设备映射细节

### 开关（PID 002）

- 只上报 `switch` 服务的 `on` 特征值
- 不处理亮度、色温等 PID 002 的附加能力
- 适用于米家智能开关、插座、继电器等以 `switch` 实体暴露的设备

### 风扇（PID 008）

- 只调用 `fan.turn_on` / `fan.turn_off`
- 不暴露风速、百分比、摆头、方向等属性
- 华为侧显示为普通开关

### 空调（PID 008）

- 状态映射：`off → 0`，`heat/cool/heat_cool/auto/dry/fan_only → 1`
- 打开时从 `hvac_modes` 中选择明确的非 `off` 模式，并调用 `climate.set_hvac_mode`
  - 优先当前模式，其次上一次运行模式，最后按 `heat_cool → auto → cool → heat → dry → fan_only` 选择
  - 不依赖 `climate.turn_on`，因为它不会处理 `auto`、`dry`、`fan_only` 等模式
- 关闭时直接 `set_hvac_mode: off`，失败再回退 `climate.turn_off`
- 不暴露目标温度、当前温度、风速、摆风

### 命名与房间

- 设备名取 HA 实体的友好名称；在 HA 中重命名桥接设备会同步到华为侧
- 房间名取实体所属设备的 HA 区域；未分配区域时使用 `Home Assistant`
- 修改名称/房间后，集成会重新发送在线状态，让 SDK 重新读取名称和房间

## 故障排查

### 添加集成时提示 unsupported_os / unsupported_arch

集成只能在 Linux amd64/aarch64 上运行。请确认 HA 运行在 Home Assistant OS、
Supervised 或 Debian/Ubuntu 容器中；Windows/macOS 无法加载 SDK。

### 华为 App 提示 PIN 错误或已过期

在集成中重新生成 PIN，并在 10 分钟内输入。PIN 不落盘，HA 重启后旧 PIN 立即失效。

### 网关显示离线

1. 检查 HA 日志中是否有 `HiLink SDK main()` 或网络错误
2. 确认 HA 主机可以访问华为云（`query.hicloud.com` 等）
3. 检查是否同时运行了其他 HA-华为桥接集成
4. 在华为 App 中删除旧网关后重新添加

### 设备没有出现在华为 App

1. 确认源实体来自 `xiaomi_home`，且域为 `switch`、`fan` 或 `climate`
2. 确认实体未被禁用，且 `entity_category` 不是 `config`/`diagnostic`
3. 打开“管理接入实体”确认已勾选
4. 点“重新扫描设备”，查看日志中的 `Bridging ... as ...` 记录
5. 华为 App 中下拉刷新或重新进入房间

### 华为 App 能开不能关 / 状态不同步

1. 在 HA 中直接操作实体，确认实体本身可控
2. 查看日志中 `Failed to turn on/off` 或 `UpdateHAStatus` 相关记录
3. 空调请确认实体支持 `climate.turn_on/off` 或 `set_hvac_mode`

### 卸载或重新添加

- **卸载**集成：设备在华为侧变为离线，SDK 保持运行，可以立即重新加载
- **删除**集成：会删除华为侧虚拟设备、退出 SDK 并清理 `.storage/ha_linkbridge/`
- 删除后如需重新添加，请**先重启 Home Assistant**，否则 SDK 可能无法重新初始化

### 日志

```yaml
logger:
  default: warning
  logs:
    custom_components.ha_linkbridge: debug
```

## 项目结构

```text
custom_components/ha_linkbridge/
├── __init__.py          # 集成入口、平台转发、卸载/删除
├── bridge.py            # 运行时：发现、状态同步、命令路由、SDK 生命周期
├── config_flow.py       # 配置流与选项流
├── const.py             # 常量与 PID 映射
├── discovery.py         # 纯函数：来源/域/实体类别过滤
├── mapping.py           # 纯函数：payload 解析、状态映射、空调模式选择
├── models.py            # Product / EntityCandidate / BridgeDevice / SN
├── native.py            # 阻塞式 SDK 调用的专用执行器
├── sdk.py               # ctypes 绑定、回调注册、平台预检
├── pin.py               # 线程安全配对 PIN
├── entity.py            # 诊断实体基类
├── sensor.py            # PIN / SN / 设备数传感器
├── binary_sensor.py     # 网关在线
├── button.py            # 新 PIN / 重新扫描
├── diagnostics.py       # 诊断下载
├── sdk/                 # 内置 HiLink SDK（第三方二进制）
└── translations/        # en / zh-Hans
```

## 开发与测试

本项目不需要安装 Home Assistant 即可运行纯逻辑单元测试：

```bash
python -m pip install pytest ruff
python -m pytest -q
python -m ruff check .
```

测试覆盖：

- PID 002 / 008 与 SDK profile index 映射
- SN 确定性与格式
- `xiaomi_home` 来源、域、实体类别、白名单过滤
- HiLink payload 解析与异常输入
- 空调开关状态和模式恢复
- PIN 生成、过期与刷新
- SDK 平台预检与内置资源完整性
- manifest / HACS / 翻译 / 许可证元数据

如需验证 Home Assistant 导入路径：

```bash
python -m venv .venv
.venv/bin/pip install homeassistant
.venv/bin/python -c "import custom_components.ha_linkbridge.config_flow"
```

## 设计说明

### 为什么用 PID 002 表示开关？

华为 HiLink SDK 内置了标准品类 profile。PID 002 是 SDK 的开关/灯具类 profile，
PID 008 是通用通断执行器类 profile。本项目按需求直接复用 SDK 内置 PID，不修改
SDK 的产品表，也不依赖外部 `product_registry.json`。

`OnTypeCheckCB` 返回的是 profile 在 C 侧数组中的**索引**，不是 PID 字符串本身：

| PID | profile index |
| --- | --- |
| 002 | 1 |
| 008 | 7 |

### 为什么所有 SDK 调用都要排队？

`HilinkSyncBrgDevStatus` 与 `UpdateHAStatus` 会获取 SDK 内部的非递归互斥锁，
批量绑定期间可能长时间持锁。如果在 HA 事件循环线程直接调用，整个 HA 会卡死；
如果在 SDK 回调线程重入，可能死锁。因此：

- 业务调用 → 单线程 `NativeExecutor.submit`，FIFO 保序
- 回调处理 → 独立的 `submit_callback` 线程
- 回调本身只做内存读写和 `call_soon_threadsafe`，绝不阻塞

### 状态缓存

SDK 可能在自己的线程上调用 `OnDevStatusCB` / `OnGetCharStateCB`。
Home Assistant 的 `hass.states` 不是线程安全的，因此回调只读取
`BridgeDevice` 中由锁保护的 `power` 缓存；HA 状态事件负责更新缓存并上报。

## 限制与免责声明

- 本项目是非官方社区项目，与华为、小米无任何隶属、授权或背书关系。
- 依赖华为 HiLink 云服务与 SDK，云端协议/服务变化可能导致不可用。
- 使用本方案接入华为账号可能带来账号限制、封禁或其他不可预期后果，风险自负。
- 仅保证开关能力；亮度、色温、风速、温度、摆风等能力不暴露。
- 仅接入 `xiaomi_home` 的 `switch`、`fan`、`climate` 实体。
- 内置 SDK 二进制来自上游 Apache-2.0 项目，详见
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [NOTICE](NOTICE)。
- 本项目按“现状”提供，不提供任何明示或暗示担保。

## 许可证

[Apache License 2.0](LICENSE)

## 致谢

特别感谢 [@Wangxiaokang666-666](https://github.com/Wangxiaokang666-666) 开发并开源了
[ha_hwhomebridge](https://github.com/Wangxiaokang666-666/ha_hwhomebridge)。

本项目在 HiLink 网关接入思路、设备状态同步实践以及内置 HiLink SDK 资产方面，
均受益于该项目的探索与分享。
