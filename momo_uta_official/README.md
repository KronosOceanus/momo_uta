# 桃歌官网

静态官网原型，位于 `momo_uta_official/`。

## 本地预览

```bash
python3 -m http.server 8765 --bind 127.0.0.1 --directory momo_uta_official
```

打开：

```text
http://127.0.0.1:8765/
```

## 当前内容

```text
index.html      页面结构：介绍、功能、截图、下载、安装、FAQ
styles.css      响应式样式
app.js          GitHub latest Release、下载按钮、移动端导航
assets/         logo 和截图
```

页面支持两套主题：暗色 `#0f1115` 和暖纸色 `#f4f2ed`，颜色变量对齐播放器 `player.css` 的 dark/light 主题。右上角按钮切换并记住选择。

页面保持普通纵向滚动；右侧页码圆点按大区块显示当前区块，点击可跳转。

修改 `styles.css` / `app.js` 后需同步更新 `index.html` 里的 `?v=` 查询串，避免浏览器继续使用旧脚本缓存。

macOS 下载按钮会请求：

```text
https://api.github.com/repos/KronosOceanus/momo_uta/releases/latest
```

Windows 下载按钮会请求：

```text
https://api.github.com/repos/KronosOceanus/momo_uta_windows/releases/latest
```

并按资产名自动匹配：

```text
momo_uta-<version>-full-arm64.dmg
momo_uta-<version>-full-x86_64.dmg
```

Windows 匹配：

```text
momo_uta-<version>-win-x64-full.zip
SHA256SUMS.txt
```

官网只展示 Windows 64 位版；下载按钮只匹配 `momo_uta-<version>-win-x64-full.zip`。失败时回退到 Releases 页面。

## 部署

GitHub Actions workflow：`.github/workflows/pages.yml`，发布 `momo_uta_official/` 到 GitHub Pages。

部署地址：

```text
https://kronosoceanus.github.io/momo_uta/
```

## 待办

```text
自定义域名
正式 OG 图片 / favicon
中文之外的语言版本
```
