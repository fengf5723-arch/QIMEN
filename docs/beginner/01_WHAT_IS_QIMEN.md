# QIMEN 是什么？

你和 ChatGPT 负责回答“为什么这样建模、用哪些变量、约束和公式怎么列”。QIMEN 负责把算出来的数字、图表和论文管住，避免改完脚本忘了改正文、漏做简单对照或交卷前版面出硬伤。

实战开局默认走**自由代码加五步核验主线**，任何赛题都能直接用：你们用熟悉的 Python 或 MATLAB 自由写代码算表画图，先用 `qimen doctor` 检查本机环境，跑出结果后用 `qimen manifest collect --verify` 登记表图并锁住 SHA-256 防篡改记录，用 `qimen figure audit` 排查图片 300 DPI 分辨率、黑白打印区分度与英文赛零中文残留，成稿后用 `qimen paper deai` 和 `qimen paper qa` 完成防改反去 AI 味校验与三段式 PDF 质检，最后用 `qimen delivery pack` 和 `qimen report` 生成官方命名交付包与离线体检报告。

如果题目里某一问刚好属于标准的时间序列预测、线性与混合整数规划、多指标综合评价或常规统计检验，也可以按需调用**内置标准引擎**（`qimen prediction run`、`qimen optimization run`、`qimen evaluation run`、`qimen statistics run`），省去重复编写同口径简单对照与防泄漏切分的时间；若是写毕业论文，则独立使用 `thesis` 入口，不混用竞赛流程。

比如，你认为仓库应该根据每天公布的需求补货。先核对清楚什么时候知道需求、库容上限是多少、怎样收费，再比较它和固定补货方法的总费用。奇门适合帮你把已有想法做扎实，不能替代你理解题意，也不保证陌生题自动拿奖；产出了 PDF，也不等于模型或结论天然正确。

你需要会打开项目目录和运行基本 Python 命令。第一份示例已附好模型与数据，先去下一页跑通它。

---

[新手首页](00_START_HERE.md) · [上一页](00_START_HERE.md) · [下一页](02_FIRST_RUN.md)
