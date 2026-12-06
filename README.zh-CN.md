# CS2 Carto 城市地图渲染器

[![CI](https://github.com/HamsterPark/cs2-carto-citymap/actions/workflows/ci.yml/badge.svg)](https://github.com/HamsterPark/cs2-carto-citymap/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

[English](README.md) · **中文**

只用 **matplotlib**，把《都市天际线 2》(Cities: Skylines II) 的存档渲染成可印刷级别的城市地图。输入是第三方
[Carto](https://github.com/taipei-native/Carto) mod 导出的 GeoJSON / GeoTIFF，输出是一张精细底图加十二张专题图。不需要
QGIS、geopandas 或 shapely。

![城市底图](gallery/city.webp)

## 图廊

| 高速与干道 | 公共交通 | 地铁线路 | 铁路线路 |
|:---:|:---:|:---:|:---:|
| ![highway](gallery/highway.webp) | ![transit](gallery/transit.webp) | ![metro](gallery/metro.webp) | ![train](gallery/train.webp) |
| **有轨电车** | **公交线路** | **航道** | **地形** |
| ![tram](gallery/tram.webp) | ![bus](gallery/bus.webp) | ![waterway](gallery/waterway.webp) | ![terrain](gallery/terrain.webp) |

[`gallery/`](gallery/) 里还有地铁 + 铁路、航运、街道和旋转 180° 的地形图。预览图都是缩到 1000 px 的
WebP；渲染器本身以 600 DPI（约 9600 px）输出底图。

## 特性

- **立交分层而匝道不断。** 把每条连通的道路 stroke 视为一个整数层变量，在每个真正的交叉处建立差分约束
  （`高 ≥ 低 + 1`），用最长路松弛求解；再逐层用"描边 → 填充"两遍绘制，于是高架正确叠压、匝道保持连续。算法与它取代的五种方案见
  [docs/road-layering.md](docs/road-layering.md)（英文）。
- **经典制图风格。** 分区按用地与密度着色，四级道路分宽度和描边，隧道虚线，铁路 / 地铁 / 电车专用配色，半透明航道，医院、学校等市政设施的字母徽标，陆地下方的微晕渲。
- **市政公用、公共服务与特殊交通。** 电力（变电站、发电 / 储能 / 水坝、输电塔）、供水与污水、垃圾处理、通信用六边形徽标；邮局、监狱、维修站、防灾避难所、墓地与火葬场用圆形徽标；另有消防瞭望塔、航天中心、直升机坪、自行车站与出租车站。电力按 POI 的 `Category` 判定、不看 `Object`，挂在综合建筑里的电厂也不会漏。
- **园区。** 读取可选的 `Area_Boundary.json` 中的 `ParkDistrict`，绘成绿色虚线边界。
- **标志性建筑与地标。** CS2 的标志性（唯一）建筑用结构化判据识别（5 级、真实分区、资产名无生长标记），按用地绘成分色菱形；景点绘成星形。
- **一次运行十三张图。** 十张专题图复用已渲染的底图（压暗、画主题、保存、移除），整套图的耗时只比底图略多。地铁、铁路、电车、公交、航运按线路分色并带描边。
- **GeoTIFF 地形。** 高程和水深从 Carto 的 UTM 栅格重投影、晕渲并合成，含标题正立的 180° 旋转版本。
- **版本化输出。** 每次运行写出 `map_<name>_vN.png`，`N` 递增，绝不覆盖旧图。
- **依赖极少。** 只有 `matplotlib`、`numpy`、`rasterio`。

## 安装

需要 Python 3.10 或更新版本。

```bash
pip install git+https://github.com/HamsterPark/cs2-carto-citymap.git
```

或者从克隆的仓库安装：

```bash
git clone https://github.com/HamsterPark/cs2-carto-citymap.git
cd cs2-carto-citymap
pip install .
```

两种方式都会得到 `cs2carto` 命令。Windows 上 `rasterio` 的轮子自带 GDAL，无需单独安装。

## 快速开始

从 [Releases](../../releases) 页面下载 **`carto-example-data.zip`**（37 MB），解压后得到含
`GeoJSON/` 和 `GeoTIFF/` 的 `Carto/` 文件夹，然后：

```bash
cs2carto --data Carto --out out
```

十三张图会写入 `out/`。常用选项：

```text
--maps city highway transit   只渲染部分地图（名称见 --help）
--dpi 150 --base-dpi 300      更快、更小的输出（默认 300 / 600）
--preview                     只出低分辨率底图和一块中心裁切，用来看徽标
--no-fill-merge               跳过跨层路口的支线汇入重绘
--split-elev                  允许道路在 7.5 m 以上的高程突变处换层
```

在桌面 CPU 上单线程渲染示例城市（24.6 万分区格、1.8 万栋建筑、2.1 万条网络要素），`--dpi 100 --base-dpi 100`
约 1.5 分钟，默认分辨率约 3.5 分钟。默认分辨率下底图是 29 MB 的 PNG，专题图各 4–8 MB。峰值内存约 6 GB，大部分来自解析成
Python 对象的 244 MB `Zoning_Boundary.json`。

## 使用你自己的城市

1. 在《都市天际线 2》里从 Paradox Mods 安装 **Carto** 并导出城市。Carto 会写出 GeoJSON、GeoTIFF 和 Shapefile 图层。
2. 把 `--data` 指向导出目录。渲染器读取：

   ```text
   Carto/
   ├── GeoJSON/  Zoning_Boundary.json  Building_Boundary.json  Network_Centerline.json
   │             Route_Centerline.json  POI_Location.json
   └── GeoTIFF/  Elevation.tif  Depth.tif
   ```

3. `cs2carto --data <该目录> --out <输出目录>`

Carto 的 GeoJSON 是带 UTF-8 BOM 的 EPSG:4326，GeoTIFF 是 UTM 投影；两者都已处理（按 BOM 读取，栅格实时重投影到同一网格）。缺少图层时会给出列出缺失文件的简短报错。

## 实现原理

```text
Carto 导出 ──► io.py        读取 GeoJSON 图层、丢弃 z、生成版本化文件名
           ──► classify.py  属性 → 颜色、样式、标记分组
           ──► layers.py    stroke → 交叉 → 差分约束 → 整数层
           ──► raster.py    重投影 Elevation/Depth、水面遮罩、晕渲
           ──► render.py    底图、同一 figure 上的十张专题图、地形图
           ──► cli.py       argparse 命令行
```

- **分层**（`layers.py`）。要素端点吸附后按 good continuation（切线偏转 60° 以内）连成 stroke。空间哈希同格的线段两两做严格内部相交检测；高差不小于
  1 m 的每个交叉给出一条 stroke 间约束。Bellman-Ford 式松弛得到最小整数分层，上限五层。高等级道路用 `butt`
  端点，每条汇入高层 stroke 的低层支线末段都在其上重绘，路口因此无缝。
- **分类**（`classify.py`）。优先使用 Carto 的结构化字段：建筑与 POI 的 `Category` 标签、分区的
  `Density`、网络的 `Object`/`Form`/`Width`。只有建筑密度和工业分区的专业化只存在于本地化名称中，对这两项用覆盖中英文的关键词后备。
- **专题图**（`render.py`）。底图只画一次。每张专题图叠一层半透明白色矩形、自己的图元和标题，保存后再全部移除。
- **栅格**（`raster.py`）。两张 GeoTIFF 用 `rasterio` 重投影到 EPSG:4326；水深重投影到高程网格，晕渲时水面不加阴影。

## 开发

```bash
git clone https://github.com/HamsterPark/cs2-carto-citymap.git
cd cs2-carto-citymap
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check . && ruff format --check .
pytest
```

测试几秒钟跑完：用合成路网覆盖几何与分层代码，覆盖分类器、IO 和命令行，并从 `tests/fixtures/carto-mini`（示例城市中央
660 m 见方、650 KB）端到端渲染全部十三张图。`scripts/make_fixture.py` 可从完整导出重新生成该 fixture。CI 在 Python 3.10
到 3.13 上跑同样的检查。

## 已知局限

- **本地化名称。** 建筑密度与工业专业化读自显示名称；英文和中文以外的游戏语言导出会退回中密度和通用工业。
- **度坐标。** 地图在 EPSG:4326 下按等比例绘制，所有容差以度为单位。Carto 把地图定位在北纬 0°，因此当前精确；放在其他纬度的导出会被拉伸。
- **层数上限与环。** 层数上限为五。自交的螺旋匝道或更深的叠层无法满足约束，求解器会记录警告并让相关 stroke 饱和（示例城市的 14,817
  条道路中有 529 条触发）。
- **字体。** 标签用 Microsoft YaHei，字母徽标用 Segoe UI Light（若已安装）；其他系统回退到 DejaVu Sans，徽标会显得更粗。
- **单线程。** 纯 Python；示例城市需要几分钟和数 GB 内存。

## 许可

- 代码：[MIT](LICENSE)。
- 图廊图片、示例城市数据与测试 fixture：[CC BY 4.0](LICENSE-ASSETS)。

## 致谢

- [Carto](https://github.com/taipei-native/Carto)：独立的第三方 mod，导出本项目读取的 GeoJSON / GeoTIFF 图层。本项目只渲染它的输出。
- Cities: Skylines II © Colossal Order / Paradox Interactive。本项目为非官方同人项目。
- 借助 Claude Code（Anthropic）开发。
