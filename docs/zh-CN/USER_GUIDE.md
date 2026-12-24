# 用户手册

## 打开软件界面
1. 快速预览：解压ZIP，双击`ui/dashboard.zh-CN.html`。这是独立静态快照，展示固定纯合成样例及两份标注来源的公开披露，不需要安装Python。
2. 需要重新计算时，安装Python 3.12并执行：
   ```bash
   python -m pip install -r requirements.txt
   python dashboard.py
   ```
3. 打开 http://127.0.0.1:8765/zh。点击**重新计算固定样例**，由CPU调用共用EACO核心，重新得到13项决策模块结果。软件不接受上传或现场数据。点击右上角语言入口可切换独立英文界面。
4. 通过**按决策领域筛选**查看容量投资、资源权益与接单、算电联合、经营核算或公开合同案例；点击**导出当前展示结果**下载中文界面JSON数据。
5. 历史表为存档回放摘要，演示不会重新运行该历史实验。商业验收始终未通过。

## 命令行及回归
```bash
python demo.py
python -m unittest discover -s tests -v
python build_dashboards.py
```
最后一项从同一Python计算重建两套静态页面。按Ctrl+C停止本地服务。仅绑定本机回环地址，不暴露到公网，不将条件结果用作容量保证、报价或设备指令。
