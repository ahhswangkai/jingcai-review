# 安装与更新

本仓库是 `jingcai-review` 技能的远程来源：规则、台账、脚本都在这里。换机器或本机没有这个技能时，从这里拉取，不要另起一套流程。

- 仓库地址：<https://github.com/ahhswangkai/jingcai-review>
- 技能安装位置：`~/.codebuddy/skills/jingcai-review`

## 本机没有这个技能时

```bash
git clone https://github.com/ahhswangkai/jingcai-review.git ~/.codebuddy/skills/jingcai-review
```

装好后新开任务，技能列表里会出现 `jingcai-review`。

## 已安装：拉取最新

```bash
git -C ~/.codebuddy/skills/jingcai-review pull
```

台账可能在别的会话或设备上更新过，每次分析前先拉一次。

## 分析后推送

```bash
git -C ~/.codebuddy/skills/jingcai-review add -A
git -C ~/.codebuddy/skills/jingcai-review commit -m "台账: <本次内容>"
git -C ~/.codebuddy/skills/jingcai-review push
```

推送前先 `pull`；远端有新提交时先合并，再推。推送需要仓库写权限，令牌存在本机 git 凭据里，换机器后要重新提供。

## 文件说明

| 文件 | 内容 |
|---|---|
| `SKILL.md` | 规则摘要与每日流程 |
| `rules-history.md` | 规则原文（条款编号以此为准） |
| `ledger.md` | 台账与滚动战绩 |
| `scripts/` | 取数、扫描、结算脚本 |
