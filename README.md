<p align="center"><img src="tools/tool/creator.png" width="150" alt="道可道Science"></p>

<h1 align="center">DaoPaperDownload</h1>

<p align="center"><b>对电脑上的 AI 说出一个人的名字，它就把这个人公开发表的论文和原始数据下载到你的电脑上，并且按照期刊等级分好类。</b></p>

例如，**只需要对AI说一句话**：

<table>
<tr><td>请用DaoPaperDownload skill下载<b>清华大学张三</b>的论文，<br>
AI能自动把张三所有公开的论文和原始数据，都下载到你电脑上。</td></tr>
<tr><td>请用DaoPaperDownload skill下载<b>深圳湾实验室</b>的论文。</td></tr>
<tr><td>请用DaoPaperDownload skill下载这个人的论文：<b>名字叫XX、20XX年在XX大学博士毕业、现在任职XX、大约多少岁、……</b>（提供任意信息都行）</td></tr>
<tr><td>请用DaoPaperDownload skill下载这几个人的论文：<b>A（XX大学）、B（YY大学），只下载2010年到2015年的论文，只下载排名前 20% 的期刊</b>。</td></tr>
</table>

……

论文少的**几分钟**就能下载好，上百篇的要**十几分钟到一小时**。你可以照常做别的事，只要电脑不关机。

---

- **说一句话就能下载**：一个人、几个人、一个课题组、一个学院，都可以。
- **重名的不会弄混**：查到好几位同名的人，会把每一位的单位、经历、研究方向、代表论文列给你看，由你来选。
- **论文和原始数据一起下**：除了 PDF 正文，还有 Supplementary Information、Source Data、视频、数据表这些附件，和论文登记在公开数据库里的数据（单个文件 100 MB 以内）。
- **按期刊档次分好类**：放进 `Top5%（1区）`、`Top5%~20%（2区）`、`Top20%~50%（3区）`、`others` 四种文件夹。
- **自动更新**：以后有了新版本，它会自己换上，不用你重新安装。

## 安装步骤（只做一次）

1. **先准备一个电脑端的 AI**，下面四个里有一个就行（网页版聊天不行）：

   <table>
   <tr>
   <td align="center"><b>腾讯 WorkBuddy</b></td>
   <td align="center"><b>OpenAI Codex</b></td>
   <td align="center"><b>Google Antigravity</b></td>
   <td align="center"><b>Claude Code</b></td>
   </tr>
   </table>

2. **然后把下面这段话整段复制，发给它：**

   ```text
   请帮我安装 DaoPaperDownload 这个技能：https://github.com/DaokedaoScience/DaoPaperDownload

   做法：先下载它的安装文件 install.py，再用 Python 运行（要 3.9 或更新的版本，电脑上没有就先帮我装一个）。
   下面几个地址是同一个文件，哪个能打开就用哪个：
   https://raw.githubusercontent.com/DaokedaoScience/DaoPaperDownload/main/install.py
   https://cdn.jsdelivr.net/gh/DaokedaoScience/DaoPaperDownload@main/install.py
   https://fastly.jsdelivr.net/gh/DaokedaoScience/DaoPaperDownload@main/install.py
   https://gcore.jsdelivr.net/gh/DaokedaoScience/DaoPaperDownload@main/install.py
   ```

> **实在装不上**，就请能打开 GitHub 的朋友帮个忙：点本页绿色的 **Code** 按钮 → **Download ZIP**，把压缩包发给你；解压到一个**以后不会删掉的地方**，再对 AI 说「请运行这个文件夹里的 `install.py`」。

## 常见问题

### 说了话，AI 却没有下载论文？

**重新开一个对话**，话里带上「DaoPaperDownload skill」。还不行，就对它说：「请先读用户主目录下 DaoPaperDownload 文件夹里的 `SKILL.md`，再照着做。」

### 提示找不到 Python？

让 AI 把命令里的 `python` 换成 `py`（Windows）或 `python3`（苹果电脑）再试。刚刚装好 Python 的，要把 AI 客户端**完全退出，再重新打开**。

### 一直显示【还没装完】？

这不是出错，是网慢，**再运行一次就会接着装**。试了很多次还不行，换一个网络，例如手机热点；或者照上面说的，请朋友把压缩包发给你。

### 为什么有些论文没有下载到？

它**只从公开、合法的地方下载**。要订阅、要付费，又没有公开全文的论文，下不到。

还有一些论文是公开的，但是网站要你本人点一下验证才给下载，这些会附上链接，你用平时的浏览器点开就能下。

### 会泄露我的信息吗？

**不上传任何个人资料**，任何人都不知道你查了谁。
