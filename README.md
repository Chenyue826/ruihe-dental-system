# 瑞禾口腔

中南大学《系统分析与设计》课程作业。患者从微信小程序预约，前台在网页确认时核对医生班次、牙椅和消毒间隔。门诊系统还涵盖接诊、复诊、收费、门店经营和员工授权。

## 微信扫码试用

<img src="demo/wechat-preview.png" alt="瑞禾口腔课程版微信临时预览码" width="220">

临时预览码生成于 2026 年 11 月 29 日 02:26。用微信扫一扫，账号 `demo`，密码 `123456`。若微信提示已过期，可按下方课程版说明重新生成。

## 查看作业

- [微信小程序 · 手机预约课程版](miniapp/course/)　下载项目后，用微信开发者工具导入 `miniapp/course`，点「预览」，用微信扫码。演示账号 `demo`，密码 `123456`。
- [微信小程序 · 完整患者端源码](miniapp/patient/)
- [系统分析与设计说明书（PDF）](design-document/瑞禾口腔预约与排班协同系统-第七版-清晰版.pdf)
- [浏览网页与手机界面](demo/gallery/瑞禾口腔界面总览.html)
- [预约演示与岗位操作](docs/使用指南.md)
- [接口、数据库与访问范围](docs/接口与数据.md)
- [本地运行与小程序联调](docs/运行说明.md)
- [预约联动验收记录](verification/双端预约核对.json) · [第七版系统分析复验](verification/第七版系统分析复验.json) · [第五版 81 项复验明细](verification/第五版回归与跨店联动.json)

用浏览器打开 [瑞禾口腔工作台](https://adc-clinic.onrender.com/)，课程账号为 `demo`，密码为 `123456`。离线查看时，下载并解压整个项目，然后用浏览器打开 `demo/offline/index.html`。GitHub 中的 HTML 链接打开的是源码。

| 目录 | 内容 |
|---|---|
| design-document | 第七版清晰版 PDF、可重新编译的 LaTeX 原稿与配图 |
| app | 网页前端、已构建页面、Python 后台、建库脚本、测试与部署配置 |
| miniapp/course | 手机预约与网页确认的联网课程版 |
| miniapp/patient | 支持档案绑定、家属代办和就诊资料的患者端 |
| demo | 可离线操作的预约演示和各岗位界面截图 |
| verification | 使用虚构资料完成的联动与岗位测试记录 |
