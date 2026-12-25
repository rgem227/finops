<div align="center">
  <img src="finops/ui/icons/app_logo.svg" width="96" alt="FinOps Logo">
  <h1>财务运营分析系统</h1>
  <p>面向软件项目的销售线索、合同交付、开票回款、人员成本、运维续保和经营分析一体化桌面系统</p>
  <p>
    <img src="https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white" alt="Python">
    <img src="https://img.shields.io/badge/PySide6-6.6-41CD52?logo=qt&logoColor=white" alt="PySide6">
    <img src="https://img.shields.io/badge/SQLite-3-003B57?logo=sqlite&logoColor=white" alt="SQLite">
    <img src="https://img.shields.io/badge/Windows-Desktop-1769E0" alt="Windows Desktop">
  </p>
</div>

## 界面预览

以下图片均由独立演示数据生成，不包含正式客户或财务数据。

| 年度运维与续保 | 运维任务和有效人日 |
|---|---|
| ![续保管理](finops/ui/help_images/07_renewals.png) | ![运维任务](finops/ui/help_images/08_maintenance_tasks.png) |

| 运维成本与分摊口径 | 报表中心 |
|---|---|
| ![运维成本](finops/ui/help_images/09_maintenance_cost.png) | ![报表中心](finops/ui/help_images/13_reports.png) |

系统内置“使用说明”页面，按业务顺序提供16步操作手册、前置条件、注意事项和脱敏截图，并支持关键词检索。

## 功能概览

- **50个业务页面、9个一级模块**：驾驶舱、线索跟进、合同与项目、收入与回款、成本与人员、资金与流水、经营分析、基础资料、系统管理。
- **线索到合同闭环**：联系人、跟进时间线、待办、用户需求版本、方案报价版本、阶段历史、商机看板和赢单转合同。
- **合同与项目**：合同草稿、财务确认、合同变更、项目交付、项目人员；年度运维合同统一挂在主合同下。
- **运维任务与运维成本**：任务自动编号、参与员工人日、员工月度分摊口径、运维人工/差旅/直接成本汇总。
- **人员成本与经营快照**：工资导入、个人扣缴、实发工资、单位承担费用、项目工作日分摊、闲置成本和期间关账。
- **开票与回款闭环**：普票/专票、红字票、付款计划、回款登记、核销、退款和收入确认。
- **资金与银行流水**：银行 `.xls/.xlsx` 导入、模板、去重、草稿收支明细、自动匹配候选和一键确认。
- **驾驶舱与报表**：未回款和质保风险、收入/回款/成本趋势、成本结构、财务预警、8类报表与 Excel 导出。
- **权限与审计**：5个角色、20项权限，界面和服务层统一校验，登录、维护、确认、关账、导入导出和恢复均留痕。
- **备份与恢复**：`.finops.zip` 同时保存数据库、附件和 SHA-256 校验清单。
- **自动升级**：共享目录或 HTTP 更新源、版本比较、下载校验、升级前整包备份、独立更新器替换和失败回滚。
- **性能**：表格每页最多渲染500行，排序和金额汇总基于全部筛选结果；10,000行界面加载与排序保持流畅。

## 业务流程

```mermaid
flowchart LR
    A[账号与权限] --> B[工作日历与参数]
    B --> C[客户/代理/员工/账户/开票主体]
    C --> D[线索与报价]
    C --> E[销售或实施合同]
    E --> F[项目交付与人员]
    E --> G[年度运维合同与任务人日]
    F --> H[月度人员成本和成本快照]
    G --> I[运维成本]
    H --> J[发票与回款]
    J --> K[银行流水与匹配核对]
    H --> L[经营分析与报表]
    I --> L
    K --> L
    L --> M[关账、审计与整包备份]
```

## 核心业务口径

```text
月度人员成本 = 应发工资 + 单位社保 + 单位公积金 + 其他单位承担费用
实发工资 = 应发工资 - 个人扣缴

普通项目标准核算成本 = 项目人员按交付工作日分摊 + 差旅费用
运维人工成本 = 员工月度成本 × 有效任务人日 ÷ 当月工作日
运维合同总成本 = 运维人工 + 已确认差旅 + 已确认直接成本
合同未回款 = 合同总额 - 已确认回款净额
```

普通销售、实施项目按交付期和工作日分摊，不要求填写工时；只有运维任务维护人日。同一员工同月同时存在交付项目和运维任务时，必须明确选择一种成本分摊口径。

## 技术栈

- Python 3.8+
- PySide6 6.6
- SQLite，金额以分存储
- openpyxl、xlrd
- PyInstaller 6.19、Pillow（构建 Windows EXE）

## 快速开始

```powershell
git clone <your-repository-url>
cd <repository-name>

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_finops.py
```

首次启动会创建系统管理员账号。正式程序不会自动生成演示客户、合同、发票或工资数据。

也可以运行：

```powershell
.\.venv\Scripts\python.exe -m finops
```

## 数据存储

源码运行默认数据目录：

```text
finops_data/
  finops.db
  files/
  backups/
  updates/
```

打包后的 EXE 默认数据目录：

```text
%LOCALAPPDATA%\FinOps\data
```

数据目录支持三种配置方式：

1. 在“系统管理 → 系统参数”中选择空目录并执行“迁移并切换”。
2. 在 `%APPDATA%\FinOps\location.json` 保存 `data_dir`。
3. 设置环境变量 `FINOPS_DATA_DIR`，优先级最高。

目录迁移会复制数据库、全部附件和备份，不删除原目录；程序重启后生效。

## 测试

```powershell
$env:QT_QPA_PLATFORM="offscreen"
$env:QT_QPA_FONTDIR="C:/Windows/Fonts"
.\.venv\Scripts\python.exe -m unittest discover -s finops\tests -v
```

测试覆盖合同、交付、成本、回款、核销、退款、银行流水、附件、权限、备份恢复、自动升级清单校验、日期控件、使用说明检索和全部50个页面。当前完整测试共50项。

## Windows 打包

安装构建依赖：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
```

执行构建：

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

输出位于 `build\release`：

```text
FinOps_0.2.5_Single.exe       单文件便携版程序
FinOps_0.2.5_Portable.zip     目录版程序
FinOps_0.2.5_Update.zip       目录版自动升级包
FinOps_Windows_x64_0.2.5_Setup.exe  Windows 64位安装程序
latest.json                   自动升级清单
FinOps\app\FinOps.exe         主程序
FinOps\updater\FinOpsUpdater.exe  独立更新器
```

如已安装 Inno Setup 6，构建脚本会生成
`FinOps_Windows_x64_0.2.5_Setup.exe`。安装程序按当前用户安装到
`%LOCALAPPDATA%\Programs\FinOps`，无需管理员权限，并创建开始菜单和可选的桌面快捷方式。

### 单文件版与目录版

- `FinOps_0.2.5_Single.exe` 是单文件便携版，复制这一个 EXE 即可运行，不需要 Python 环境。启动时会解压到系统临时目录，启动速度比目录版稍慢。
- `FinOps_0.2.5_Portable.zip` 是完整目录版，解压后运行 `app\FinOps.exe`，启动更直接，适合长期使用。
- 两种版本的数据都保存在独立的数据目录中，不会写入程序目录；升级单文件版时只替换该 EXE。
- 单文件版内置独立更新器；首次运行后，后续版本可在“系统管理 → 软件升级”中自动下载、校验、备份、替换和失败回滚。

## 自动升级

客户端默认使用两个固定清单地址，并按以下顺序尝试：

```text
https://gitee.com/rgem/finops/raw/master/update/latest.json
https://raw.githubusercontent.com/rgem227/finops/main/update/latest.json
```

客户端优先读取 Gitee 清单；如果无法访问、清单格式或校验信息无效，再切换到 GitHub 清单。每次发版只需更新 `update/latest.json` 中的版本、校验值和版本专属下载地址，并把升级包同时上传到 Gitee 与 GitHub Release，不需要修改客户端配置。安装时优先尝试 `gitee_download_url` 或 `gitee_single_download_url`，新版再回退到 `github_download_url` 或 `github_single_download_url`。兼容字段 `download_url` 与 `single_download_url` 也指向 Gitee，确保固定读取 GitHub 清单的 `0.2.3` 客户端能够升级；旧清单没有 `github_*` 字段时仍按原逻辑使用兼容字段回退。“软件升级”页面只保留检查更新和下载安装操作。内部部署如需覆盖地址，可使用环境变量 `FINOPS_UPDATE_URL`。升级流程：

1. 按 Gitee、GitHub 的顺序读取更新清单并比较 `APP_VERSION`，采用第一个完整可用的清单。
2. 按 Gitee、GitHub 的顺序下载升级包。目录版下载 `Update.zip` 并校验 SHA-256 和 ZIP 安全路径；单文件版下载新的 `Single.exe` 并校验 SHA-256 和 EXE 文件头。候选地址不可用或校验失败时自动尝试下一个地址。
3. 自动创建数据库、附件和备份整包。
4. 主程序退出；目录版替换程序目录，单文件版在程序所在目录原子替换单个 EXE。
5. 启动新版并执行健康检查。
6. 启动失败时恢复旧程序和升级前数据备份。

源码开发环境只允许检查和下载，不会覆盖源代码；自动替换仅在打包后的 EXE 中启用。

## 项目结构

```text
finops/
  services/          业务服务、权限、备份、成本、自动升级
  ui/                PySide6页面、控件、主题、Logo和说明截图
  schema.py          SQLite迁移定义
  updater.py         独立更新器
  tests/             核心与界面测试
packaging/
  finops.spec        主程序PyInstaller配置
  finops_single.spec 单文件主程序PyInstaller配置
  updater.spec       更新器PyInstaller配置
  updater_single.spec 单文件更新器PyInstaller配置
  FinOps.iss         Inno Setup脚本
  build.ps1          发布包构建脚本
doc/                 正式版设计和界面功能设计
run_finops.py        主程序入口
run_finops_updater.py 更新器入口
```

## 发布安全说明

仓库已通过 `.gitignore` 排除：

- `finops_data/`、SQLite数据库、正式附件和备份
- 根目录中的业务Excel、PDF和CSV
- 可能含真实客户、医院、员工和工资信息的资料导入工具
- 含真实业务示例的内部技术路线文档
- `.venv/`、旧 `demo/`、截图产物、`build/` 和本地工具目录

上传 GitHub 前建议执行：

```powershell
git status --short --ignored
```

确认没有数据库、业务文件、真实客户名称或个人信息后再提交。

## 文档

- [正式版设计基线](doc/财务运营分析系统_正式版设计_v2.md)
- [界面与功能设计](doc/财务运营分析系统_界面与功能设计.md)
- [版本发布说明](RELEASE_NOTES.md)

## 当前边界

- 当前为本地桌面 C/S 架构，多台电脑之间不共享同一个中心数据库。
- 附件通过系统默认程序打开，暂不提供内置 Office/图片预览、OCR 或批注。
- 单附件上限50MB。
- 备份为手动整包备份，暂未提供定时任务和保留周期。
- 自动升级需要可访问的共享目录或 HTTP 更新源。
- 发布新版本时必须更新 `update/latest.json`，并把对应升级包上传为 Gitee Release 和 GitHub Release 资产；Gitee 清单和仓库代码也要保持同步。

## License

本项目采用 [MIT License](LICENSE)。
