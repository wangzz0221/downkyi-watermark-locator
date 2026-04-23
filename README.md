# Watermark Locator for DownKyiCore

一个用于辅助 [downkyicore](https://github.com/yaobiao131/downkyicore) 去水印功能的小工具。  
核心目标：**从视频静态帧中自动/手动定位水印像素坐标**，输出 `宽/高/X/Y`，再填回哔哩下载姬（DownKyi）界面。

## 背景

在 DownKyi 的去水印界面中，通常是基于封面图进行框选。  
但实际使用中会遇到一个问题：

- 封面图可能没有水印；
- 水印只在视频播放画面中出现；
- 直接靠封面框选会导致坐标不准或无效。

因此，本工具采用以下流程：

1. 先从视频里截取一张**包含水印**的静态帧（可用剪映、播放器截图等）；
2. 用本工具对截图进行水印定位；
3. 获取 `宽/高/X/Y` 后，填入 DownKyi 去水印参数。

## 效果截图
![DownKyi 去水印界面](./assets/GUI.png)

**哔哩下载姬应用**

![DownKyi 去水印界面](./assets/downkyi-ui.png)

## 功能特性

- 自动检测左上角台标/角标水印（常见视频台标场景）；
- 支持模板匹配定位（提供 `--watermark` 模板图）；
- 支持 GUI 交互：
  - 先显示自动检测框；
  - 不准确时可手动拖拽重框；
  - 实时显示 `W/H/X/Y`；
  - 确认后直接输出最终坐标。

## 环境要求

- Python 3.9+
- OpenCV (`opencv-python`)
- NumPy

## 安装依赖

```bash
pip install opencv-python numpy
```

## 使用方法

脚本文件：`watermark_locator.py`

### 1. 推荐：GUI 自动检测 + 人工确认

```bash
python watermark_locator.py "你的截图.png" --gui
```

操作说明：

- 鼠标左键拖拽：手动框选
- `Enter` / `Space`：确认当前框
- `A`：恢复自动检测框
- `R`：清空当前框
- `Q` / `Esc`：退出
- 也支持点击窗口右上角 `X` 关闭

输出示例：

```text
宽:153 高:54 X:84 Y:66
```

### 2. 自动检测（无 GUI）

```bash
python watermark_locator.py "你的截图.png"
```

### 3. 模板匹配（有水印模板图时）

```bash
python watermark_locator.py "你的截图.png" --watermark "水印模板.png" --gui
```

## 与 DownKyi 的配合流程

1. 在视频中找到一个水印清晰的时间点；
2. 使用剪映或播放器导出该帧图片；
3. 运行本工具，得到 `宽/高/X/Y`；
4. 打开 DownKyi 的去水印界面，将结果填入：
   - 宽 -> `宽`
   - 高 -> `高`
   - X -> `X`
   - Y -> `Y`
5. 执行去水印。

## 注意事项

- 本工具默认针对左上角台标场景优化；
- 若水印在其他位置、透明度极低或画面干扰很大，建议使用 `--gui` 手动校正；
- 坐标以图片左上角为原点，单位为像素；
- 请确保截图分辨率与实际待处理视频一致，否则坐标可能偏移。

## License

本仓库仅作为 downkyicore 的辅助坐标定位工具示例。
